"""Opt-in instructor inspection routes. No LLM generation or embedding vectors exposed."""
import os
import time
from typing import Literal
from pathlib import Path
from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from .db import Course, Project, Artifact, Chunk, Interview, PipelineEvent
from .documents import inspect_document
from .retrieval import criterion_query


class DebugQuery(BaseModel):
    query: str = Field(default='', max_length=2000)
    limit: int = Field(default=5, ge=1, le=20)
    criterion_id: str | None = None
    profile: Literal['baseline','competency','hybrid','rerank12','hybrid_rerank','small_hybrid','large_hybrid'] = 'baseline'
    assess_sufficiency: bool = False
    purpose: Literal['answer','interview'] = 'answer'


def install_debugger(app, Session, pipeline, instructor, project_access):
    def authorized(user=Depends(instructor)):
        if os.getenv('RETRIEVAL_DEBUG_ENABLED', 'false') != 'true':
            raise HTTPException(404, 'Retrieval debugger is disabled.')
        return user

    @app.get('/api/debug/courses')
    def courses(user=Depends(authorized)):
        with Session() as db:
            return [{'id': c.id, 'name': c.name} for c in db.scalars(select(Course).where(Course.instructor_id == user.id))]

    @app.get('/api/debug/courses/{course_id}/projects')
    def projects(course_id: str, user=Depends(authorized)):
        with Session() as db:
            course = db.get(Course, course_id)
            if not course or course.instructor_id != user.id:
                raise HTTPException(403, 'Course access denied.')
            return [{'id': p.id, 'title': p.title} for p in db.scalars(select(Project).where(Project.course_id == course_id))]

    @app.get('/api/debug/projects/{project_id}')
    def project(project_id: str, user=Depends(authorized)):
        with Session() as db:
            p = project_access(db, project_id, user)
            return {'id': p.id, 'title': p.title, 'course_id': p.course_id, 'rubric': p.rubric,
                    'documents': [{'id': a.id, 'filename': a.filename} for a in db.scalars(select(Artifact).where(Artifact.project_id == p.id))],
                    'failed_uploads': [{'filename': e.filename, 'stage': e.stage, 'error_code': e.error_code,
                                       'at': e.created_at.isoformat()} for e in db.scalars(select(PipelineEvent).where(
                                           PipelineEvent.project_id == p.id, PipelineEvent.operation == 'upload').order_by(PipelineEvent.created_at.desc()).limit(50))]}

    @app.get('/api/debug/projects/{project_id}/documents/{artifact_id}')
    def document(project_id: str, artifact_id: str, user=Depends(authorized)):
        with Session() as db:
            project_access(db, project_id, user)
            artifact = db.scalar(select(Artifact).where(Artifact.id == artifact_id, Artifact.project_id == project_id))
            if not artifact:
                raise HTTPException(404, 'Document not found in this project.')
            origin = 'persisted at upload' if artifact.extraction else 'reparsed locally from stored original; legacy extraction metadata was not recorded'
            try:
                inspection = artifact.extraction or inspect_document(artifact.filename, artifact.content)
            except ValueError:
                inspection = {'status': 'failed', 'units': [], 'warnings': ['Local re-extraction failed.'], 'error': 'extraction_failed'}
            return {**inspection, 'id': artifact.id, 'filename': artifact.filename,
                    'type': Path(artifact.filename).suffix.lower(), 'bytes': len(artifact.content),
                    'sha256': artifact.digest, 'project_id': project_id, 'metadata_origin': origin}

    @app.get('/api/debug/projects/{project_id}/chunks')
    def chunks(project_id: str, user=Depends(authorized)):
        with Session() as db:
            p = project_access(db, project_id, user)
            result = []
            for a in db.scalars(select(Artifact).where(Artifact.project_id == project_id).order_by(Artifact.id)):
                rows = db.scalars(select(Chunk).where(Chunk.project_id == project_id, Chunk.artifact_id == a.id)).all()
                # Legacy uploads have no ordinal: infer from exact location, never UUID order.
                from .documents import source_location
                rows.sort(key=lambda c: (source_location(c.source).get('page', 0), source_location(c.source).get('line_start', 0), source_location(c.source).get('char_start', 0)))
                result += [pipeline.chunk_info(c, a, p, i) for i, c in enumerate(rows)]
            return result

    @app.post('/api/debug/projects/{project_id}/retrieve')
    def retrieve(project_id: str, body: DebugQuery, user=Depends(authorized)):
        with Session() as db:
            p = project_access(db, project_id, user)
            query = body.query.strip()
            if body.criterion_id is not None:
                criterion = next((c for c in p.rubric if c['id'] == body.criterion_id), None)
                if criterion is None:
                    raise HTTPException(422, 'Select a criterion from this project.')
                query = criterion_query(criterion)
        if not query:
            raise HTTPException(422, 'Enter a nonempty query or select a rubric criterion.')
        try:
            result = pipeline.search(project_id, query, body.limit, body.profile)
            if body.assess_sufficiency:
                started=time.perf_counter()
                result['sufficiency'] = pipeline.assess(query,result['context'],body.purpose)
                result['sufficiency_ms'] = (time.perf_counter()-started)*1000
                result['abstain'] = result['sufficiency']['status']!='sufficient'
                result['answer_message'] = ('Insufficient supporting project evidence. No project-specific answer is authorized.'
                    if result['abstain'] else 'Provisional evidence-sufficiency check passed; no answer has been generated.')
            result['context_note'] += ' Interview engine uses k=4; choose k=4 for a matching preview.'
            return result
        except HTTPException:
            pipeline.failure(project_id, 'retrieval', 'search', error_code='configuration_rejected')
            raise
        except Exception as exc:
            pipeline.failure(project_id, 'retrieval', 'search')
            raise HTTPException(502, 'Retrieval failed. Check provider configuration and diagnostics.') from exc

    @app.get('/api/debug/projects/{project_id}/diagnostics')
    def diagnostics(project_id: str, user=Depends(authorized)):
        with Session() as db:
            project_access(db, project_id, user)
        return pipeline.diagnostics(project_id)

    @app.get('/api/debug/projects/{project_id}/generation-contexts')
    def generation_contexts(project_id: str, user=Depends(authorized)):
        with Session() as db:
            project_access(db, project_id, user)
            result = []
            for row in db.scalars(select(Interview).where(Interview.project_id == project_id).order_by(Interview.created_at.desc())):
                questions = [h['question'] for h in row.state.get('history', [])]
                current = row.state.get('current_question')
                if current and not any(q['id'] == current['id'] for q in questions):
                    questions.append(current)
                for q in questions:
                    result.append({'interview_id': row.id, 'question_id': q['id'], 'question': q['text'],
                        'query': q.get('retrieval_query'), 'context': q.get('retrieval_context'),
                        'cited_sources': q.get('sources', []),
                        'ranked_context':q.get('ranked_context'), 'sufficiency':q.get('evidence_sufficiency'),
                        'grounding_review':q.get('grounding_review'),'question_kind':q.get('question_kind'),
                        'generator_called':q.get('generator_called'),'generation_discarded':q.get('generation_discarded'),
                        'status': ('Generator not called; server-authored hypothetical' if q.get('generator_called') is False else
                                   'recorded exact context' if 'retrieval_context' in q else 'NOT RECORDED: legacy question has cited subset only')})
            return result
