"""One retrieval path shared by interviews, debugger and benchmark evaluation."""
import math
import os
import time
import uuid
from sqlalchemy import select, cast, text
from pgvector.sqlalchemy import Vector
from fastapi import HTTPException
from .db import Project, Chunk, Artifact, PipelineEvent
from .documents import source_location, token_estimate
from .retrieval_options import PROFILES, profile_dict, reformulate, bm25, rerank_scores
from .sufficiency import assess
from .project_text import normalize_source, complete_sentences

DIMENSIONS = 256


def criterion_query(criterion):
    return f'{criterion["name"]} {criterion["criteria"]}'


def validate_embedding(vector):
    if vector is None or len(vector) != DIMENSIONS or not all(math.isfinite(float(v)) for v in vector):
        raise ValueError('Embedding must contain exactly 256 finite numbers.')
    if not any(float(v) != 0 for v in vector):
        raise ValueError('A zero embedding cannot support cosine retrieval.')
    return [float(v) for v in vector]


class RetrievalPipeline:
    def __init__(self, engine, Session, llm):
        self.engine, self.Session, self.llm = engine, Session, llm
        self.mode = os.getenv('LLM_PROVIDER', 'test')

    def descriptor(self):
        return {'provider': self.mode, 'mode': 'real' if self.mode == 'openai' else 'deterministic test data',
                'model': os.getenv('OPENAI_EMBEDDING_MODEL', 'text-embedding-3-small') if self.mode == 'openai' else 'sha256-bag-of-words-v1',
                'dimensions': DIMENSIONS,
                'space_key': self.mode + ':' + os.getenv('OPENAI_EMBEDDING_MODEL', 'text-embedding-3-small')}

    def failure(self, project_id, operation, stage, filename='', error_code='operation_failed'):
        # Never persist provider exception messages, credentials, queries or failed document bytes.
        with self.Session.begin() as db:
            db.add(PipelineEvent(id=str(uuid.uuid4()), project_id=project_id, operation=operation,
                                 stage=stage, filename=filename, error_code=error_code))

    def chunk_info(self, chunk, artifact, project, index):
        stored = chunk.details or {}
        return {'id': chunk.id, 'text': chunk.text, 'source': chunk.source, 'project_id': chunk.project_id,
                'normalized_text':stored.get('normalization',{}).get('text',normalize_source(chunk.text)['text']),
                'normalization':stored.get('normalization',{}),
                'document_id': artifact.id, 'filename': artifact.filename,
                'location': stored.get('location', source_location(chunk.source)),
                'chunk_index': stored.get('chunk_index', index), 'token_estimate': token_estimate(chunk.text),
                'chunking_profile':stored.get('chunking_profile','baseline (legacy or default)'),
                'token_method': 'ceil(characters / 4); estimate only',
                'embedding_status': 'stored' if chunk.embedding is not None and len(chunk.embedding) else 'missing',
                'embedding_dimension': len(chunk.embedding) if chunk.embedding is not None else None,
                'embedding': stored.get('embedding') or {'space_key': project.embedding_provider,
                    'mode': 'deterministic test data' if project.embedding_provider.startswith('test:') else 'legacy provenance; model not independently recorded',
                    'model': 'sha256-bag-of-words-v1' if project.embedding_provider.startswith('test:') else project.embedding_provider},
                'indexing_status': 'stored; exact scan (no ANN index)',
                'metadata_origin': 'persisted at upload' if stored else 'reconstructed from legacy citation; index inferred from source order'}

    def search(self, project_id, query, limit=4, profile='baseline', artifact_id=None):
        started = time.perf_counter()
        options = PROFILES[profile]
        original_query = query
        desc = self.descriptor()
        pg = self.engine.dialect.name == 'postgresql'
        with self.Session() as db:
            p = db.get(Project, project_id)
            if not p:
                raise HTTPException(404, 'Project not found.')
            if p.embedding_provider and p.embedding_provider != desc['space_key']:
                raise HTTPException(409, 'Embedding provider changed. Create a new project and re-upload artifacts before searching.')
            competency_id = None
            if options.reformulate:
                query, competency_id = reformulate(query,p.rubric)
            embedding = validate_embedding(self.llm.embed([query])[0])
            # Project is resolved by authorized callers; both SQL filters are explicit.
            filters = (Chunk.project_id == project_id, Project.course_id == p.course_id)
            if artifact_id:filters += (Chunk.artifact_id == artifact_id,)
            if pg:
                distance = cast(Chunk.embedding, Vector(DIMENSIONS)).cosine_distance(embedding)
                statement = select(Chunk, distance.label('raw')).join(Project, Project.id == Chunk.project_id).where(*filters).order_by(distance, Chunk.source, Chunk.id)
                if not options.hybrid:
                    statement = statement.limit(max(limit,options.candidates) if options.rerank else limit)
                rows = list(db.execute(statement).all())
            else:
                chunks = db.scalars(select(Chunk).join(Project, Project.id == Chunk.project_id).where(*filters)).all()
                rows = [(c, sum(a*b for a, b in zip(validate_embedding(c.embedding), embedding, strict=True))) for c in chunks]
                rows.sort(key=lambda row: (-row[1], row[0].source, row[0].id))
                if not options.hybrid:
                    rows = rows[:max(limit,options.candidates) if options.rerank else limit]
            ranking = {}
            if options.chunking!='baseline' and any((c.details or {}).get('chunking_profile','baseline')!=options.chunking for c,_ in rows):
                raise HTTPException(409,f'This experimental profile requires a new project indexed with CHUNKING_PROFILE={options.chunking}. Existing vectors were not changed.')
            ranking_metric = 'cosine_distance' if pg else 'inner_product'
            if options.hybrid:
                vector_top = rows[:options.candidates]
                lexical_scores = bm25(original_query,[c.text for c,_ in rows])
                lexical_order = sorted(range(len(rows)),key=lambda i:(-lexical_scores[i],rows[i][0].source))
                lexical_top = [rows[i] for i in lexical_order[:options.candidates] if lexical_scores[i]>0]
                for candidates in [vector_top,lexical_top]:
                    for rank,(chunk,_) in enumerate(candidates,1):
                        ranking[chunk.id] = ranking.get(chunk.id,0)+1/(60+rank)
                rows = [row for row in rows if row[0].id in ranking]
                rows.sort(key=lambda row:(-ranking[row[0].id],row[0].source,row[0].id))
                ranking_metric = 'reciprocal_rank_fusion_k60'
            if options.rerank:
                lexical = rerank_scores(original_query,[c.text for c,_ in rows])
                # Keep initial ranking as a deterministic tie breaker; no gold labels are used.
                indexed = list(enumerate(rows))
                indexed.sort(key=lambda item:(-lexical[item[0]],item[0]))
                rows = [row for _,row in indexed]
                ranking = {row[0].id:lexical[i] for i,row in indexed}
                ranking_metric = 'best_sentence_bm25'
            rows = rows[:limit]
            results = []
            for rank, (chunk, raw) in enumerate(rows, 1):
                artifact = db.get(Artifact, chunk.artifact_id)
                info = self.chunk_info(chunk, artifact, p, None)
                info.update(rank=rank, raw_value=float(raw), metric='cosine_distance' if pg else 'inner_product',
                            better='lower' if pg else 'higher', course_id=p.course_id,
                            backend='pgvector exact scan' if pg else 'SQLite Python exact vector scan',
                            query_embedding=desc)
                info.update(ranking_metric=ranking_metric, ranking_score=ranking.get(chunk.id,float(raw)),
                            ranking_better='higher' if (options.hybrid or options.rerank or not pg) else 'lower')
                results.append(info)
        context = [{'id': r['id'], 'source': r['source'], 'text': r['normalized_text'],'raw_text':r['text'],
                    'normalization':r['normalization']} for r in results]
        return {'query': query, 'original_query':original_query,'selected_competency':competency_id,
                'profile':profile_dict(profile),'ranking_metric':ranking_metric,
                'limit': limit, 'results': results, 'context': context,
                'query_ms': (time.perf_counter() - started)*1000, 'query_embedding': desc,
                'backend': 'pgvector exact scan' if pg else 'SQLite Python exact vector scan',
                'metric': 'cosine_distance' if pg else 'inner_product', 'better': 'lower' if pg else 'higher',
                'unsupported_policy': 'Raw retrieval always returns top-k available chunks. Evidence sufficiency is a separate assessment: optional in this debugger and mandatory for new interview questions. A high rank alone does not authorize a factual answer.',
                'context_note': 'Raw retrieved context preview. New interview generators receive only source quotations approved by the separate sufficiency check. Inspect recorded generation contexts for exact forwarded input.'}

    def assess(self, query, evidence, purpose='answer'):
        return assess(getattr(self,'assessment_provider',self.llm),query,evidence,purpose)

    def evidence(self, project_id, query, limit=4, profile='baseline', artifact_id=None):
        try:
            return self.search(project_id, query, limit, profile, artifact_id)['context']
        except Exception:
            self.failure(project_id, 'retrieval', 'search')
            raise

    def project_context(self,project_id,artifact_id=None):
        with self.Session() as db:
            if artifact_id:
                artifact=db.get(Artifact,artifact_id)
                if not artifact or artifact.project_id!=project_id:
                    raise HTTPException(404,'Report not found in this project.')
                if (artifact.extraction or {}).get('profile'):return artifact.extraction['profile']
                from .project_text import extractive_profile
                chunks=db.scalars(select(Chunk).where(Chunk.project_id==project_id,Chunk.artifact_id==artifact_id))
                return extractive_profile([{'id':c.id,'source':c.source,'text':normalize_source(c.text)['text']} for c in chunks])
            p=db.get(Project,project_id)
            return p.profile if p else {}

    def interview_evidence(self,project_id,query,artifact_id=None):
        """Expand ranked hits with same-document neighbours and cited profile anchors, scoped to this project."""
        hits=self.evidence(project_id,query,limit=6,artifact_id=artifact_id)
        profile=self.project_context(project_id,artifact_id)
        with self.Session() as db:
            project=db.get(Project,project_id)
            statement=select(Chunk).where(Chunk.project_id==project_id)
            if artifact_id:statement=statement.where(Chunk.artifact_id==artifact_id)
            chunks=list(db.scalars(statement))
            byid={c.id:c for c in chunks}
            selected=[h['id'] for h in hits]
            profile_ids=[i for claim in (profile or {}).values() if isinstance(claim,dict) for i in claim.get('source_ids',[])]
            selected+=profile_ids
            # Add neighbouring paragraph chunks without pretending they share one source offset.
            seeds=set(selected)
            for chunk in chunks:
                if chunk.id in seeds:
                    index=(chunk.details or {}).get('chunk_index')
                    if index is not None:
                        selected.extend(c.id for c in chunks if c.artifact_id==chunk.artifact_id and abs((c.details or {}).get('chunk_index',-100)-index)==1)
            result=[]
            for cid in dict.fromkeys(selected):
                c=byid.get(cid)
                if not c:continue
                norm=(c.details or {}).get('normalization') or normalize_source(c.text)
                if not complete_sentences(norm['text']) or norm.get('warnings'):continue
                result.append({'id':c.id,'artifact_id':c.artifact_id,'source':c.source,'text':norm['text'],'raw_text':c.text,'normalization':norm})
                if len(result)>=24:break
            return result

    def document_evidence(self,project_id,artifact_id):
        """Return coherent passages from the selected report in document order."""
        with self.Session() as db:
            artifact=db.get(Artifact,artifact_id)
            if not artifact or artifact.project_id!=project_id:
                raise HTTPException(404,'Report not found in this project.')
            chunks=db.scalars(select(Chunk).where(
                Chunk.project_id==project_id,Chunk.artifact_id==artifact_id
            )).all()
            chunks.sort(key=lambda c:(c.details or {}).get('chunk_index',0))
            result=[]
            for chunk in chunks:
                norm=(chunk.details or {}).get('normalization') or normalize_source(chunk.text)
                if not norm['text'].strip():
                    continue
                result.append({'id':chunk.id,'source':chunk.source,'text':norm['text']})
            return result

    def diagnostics(self, project_id):
        with self.Session() as db:
            chunks = db.scalars(select(Chunk).where(Chunk.project_id == project_id)).all()
            artifacts = db.scalars(select(Artifact).where(Artifact.project_id == project_id)).all()
            events = db.scalars(select(PipelineEvent).where(PipelineEvent.project_id == project_id).order_by(PipelineEvent.created_at.desc())).all()
            project = db.get(Project, project_id)
        pg_version = None
        if self.engine.dialect.name == 'postgresql':
            with self.engine.connect() as connection:
                pg_version = connection.execute(text("SELECT extversion FROM pg_extension WHERE extname='vector'")).scalar()
        desc = self.descriptor()
        warnings = []
        if self.mode != 'openai':
            warnings.append('Semantic embeddings are NOT active: deterministic hashed lexical test vectors are in use.')
        if self.engine.dialect.name != 'postgresql':
            warnings.append('PostgreSQL/pgvector is NOT active. Current retrieval scans vectors stored in SQLite JSON.')
        if project.embedding_provider and project.embedding_provider != desc['space_key']:
            warnings.append('Stored project embedding space differs from the current query provider; searches will be rejected.')
        return {'project_id': project_id, 'embedding': desc, 'stored_space': project.embedding_provider,
                'database_backend': self.engine.dialect.name, 'pgvector_extension': pg_version,
                'indexed_documents': len(artifacts), 'indexed_chunks': len(chunks),
                'missing_embeddings': sum(c.embedding is None or len(c.embedding) == 0 for c in chunks),
                'invalid_embedding_dimensions': sum(c.embedding is not None and len(c.embedding) != DIMENSIONS for c in chunks),
                'failed_extractions': sum(e.operation == 'upload' and e.stage == 'extraction' for e in events),
                'failed_indexing_jobs': sum(e.operation == 'upload' and e.stage == 'indexing' for e in events),
                'retrieval_errors': sum(e.operation == 'retrieval' for e in events),
                'events': [{'operation': e.operation, 'stage': e.stage, 'filename': e.filename,
                            'error_code': e.error_code, 'at': e.created_at.isoformat()} for e in events[:50]],
                'history_note': 'Synchronous attempts, not background jobs. Failure tracking begins with migration 002; legacy failures are unknown. Counts include repeat attempts.',
                'warnings': warnings}
