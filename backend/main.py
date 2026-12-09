import hashlib
import logging
import os
import secrets
import threading
import time
import uuid
from pathlib import Path
from contextlib import asynccontextmanager
from dotenv import load_dotenv
from fastapi import FastAPI, Depends, HTTPException, UploadFile, File, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from sqlalchemy import select, text
from .db import Base, User, Course, Project, Artifact, Chunk, Interview, Reflection, AuthSession, database
from .schemas import Answer, ReflectionInput
from .documents import extract, extract_records, inspect_document, source_location, token_estimate
from .providers import provider
from .engine import InterviewEngine
from .retrieval import RetrievalPipeline, validate_embedding
from .interview_trace import capture_calls
from .file_records import store_project_document
from .file_records import migrate_conversation_user_id
from .identity_migration import migrate_legacy_cognito_users

load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=False)
logger = logging.getLogger('align')


def uid():
    return str(uuid.uuid4())


def create_app(database_url=None, llm_override=None):
    Path('runtime').mkdir(exist_ok=True)
    if os.getenv('SYNTHETIC_ONLY','true') != 'true':
        raise RuntimeError('Real student collection is disabled pending Dr. Gupta, IRB, security and deployment approval.')
    from .voice_models import VoiceTurn, Consent
    from .voice import install_voice, seed_credentials
    from sqlalchemy.engine import make_url
    configured_url = database_url or os.getenv('DATABASE_URL','sqlite:///./runtime/student-defense.db')
    parsed = make_url(configured_url)
    protected = Path(__file__).resolve().parents[2] / 'Code'
    if parsed.drivername.startswith('sqlite') and parsed.database:
        target = Path(parsed.database).resolve()
        if target == protected or protected in target.parents:
            raise RuntimeError('Cannot use a database in the original Code folder.')
    if parsed.drivername.startswith('postgresql') and not (parsed.database or '').startswith('student_defense'):
        raise RuntimeError('Use a dedicated student_defense PostgreSQL database.')
    database_url = configured_url
    engine, Session = database(database_url)
    llm = llm_override or provider()
    mutation_lock = threading.Lock()

    @asynccontextmanager
    async def lifespan(app):
        if engine.dialect.name == 'postgresql':
            with engine.begin() as connection:
                connection.execute(text('CREATE EXTENSION IF NOT EXISTS vector'))
        Base.metadata.create_all(engine)
        for old_user_id, new_user_id in migrate_legacy_cognito_users(
                Session, os.getenv('AUTH_MODE', 'password')):
            migrate_conversation_user_id(old_user_id, new_user_id)
        if os.getenv('DEMO_MODE', 'true') == 'true':
            with Session.begin() as db:
                if not db.get(User,'workspace-owner'):
                    db.add(User(id='workspace-owner',name='Local demo workspace',role='system'))
                if not db.get(User,'student'):
                    db.add(User(id='student',name='Demo student',role='student'))
                if not db.get(Course,'demo'):
                    db.add(Course(id='demo',name='Student project workspace',instructor_id='workspace-owner'))
        with Session.begin() as db:
            if os.getenv('AUTH_MODE','password')=='password':
                seed_credentials(db)
            if not db.scalar(select(Project)):
                db.add(Project(id='assigned-project',title='NLP project defense · synthetic assignment',course_id='demo',student_id='student',rubric=[],profile={}))
        yield

    app = FastAPI(title='Student Voice Defense', version='0.1.0-voice', lifespan=lifespan)
    app.state.Session = Session
    pipeline = RetrievalPipeline(engine, Session, llm)
    app.state.retrieval = pipeline
    app.add_middleware(CORSMiddleware, allow_origins=['http://localhost:5173', 'http://127.0.0.1:5173'], allow_methods=['GET', 'POST', 'PUT'], allow_headers=['Authorization', 'Content-Type'])

    @app.exception_handler(Exception)
    async def unexpected_error(request, exc):
        from fastapi.responses import JSONResponse
        logger.exception('Request failed: %s', request.url.path, exc_info=exc)
        return JSONResponse(status_code=502, content={'detail': 'The operation could not complete. Check the provider or database configuration and retry. Your previous saved state is retained.'})

    def authenticated(authorization: str = Header(default='')):
        token = authorization.removeprefix('Bearer ')
        with Session() as db:
            auth = db.get(AuthSession, hashlib.sha256(token.encode()).hexdigest())
            if not auth or auth.expires_at < time.time():
                raise HTTPException(401, 'Sign in to continue.')
            return db.get(User, auth.user_id)

    def project_access(db, project_id, user):
        project = db.get(Project, project_id)
        if not project:
            raise HTTPException(404, 'Project not found.')
        if user.role!='student' or project.student_id!=user.id:
            raise HTTPException(403, 'This project is available to its assigned student only.')
        return project

    def interview_access(db, interview_id, user):
        interview = db.get(Interview, interview_id)
        if not interview:
            raise HTTPException(404, 'Interview not found.')
        project_access(db, interview.project_id, user)
        if user.role == 'student' and interview.student_id != user.id:
            raise HTTPException(403, 'This interview belongs to another student.')
        return interview

    def chunks_for(project_id):
        with Session() as db:
            return [{'id': c.id, 'source': c.source, 'text': c.text} for c in db.scalars(select(Chunk).where(Chunk.project_id == project_id))]

    def retrieve(project_id, query, limit=4):
        return pipeline.evidence(project_id, query, limit)

    controller = InterviewEngine(llm,pipeline.interview_evidence,pipeline.assess,pipeline.project_context,pipeline.document_evidence)

    def normalize_question_retry(row):
        if row.status not in {'active','completed','question_retry'}:
            row.status='question_retry'
            row.state={**row.state,'status':'question_retry','current_question':None,
                'generation_error':'The paper-based question needs to be prepared again.'}
        elif row.status=='active' and not (row.state.get('current_question') or {}).get('quality_validation',{}).get('approved'):
            row.status='question_retry'
            row.state={**row.state,'status':'question_retry','current_question':None,
                'generation_error':'The paper-based question needs to be prepared again.'}

    def public_interview(row, db, user):
        if user.role!='student':
            raise HTTPException(403,'Student access only.')
        normalize_question_retry(row)
        state = row.state
        report=report_for(row,db)
        report_info={'artifact_id':report.id if report else None,'report_name':report.filename if report else None}
        incomplete = prematurely_completed(row)
        current=state.get('current_question') if row.status=='active' else None
        return {**report_info,'id':row.id,'project_id':row.project_id,
            'status':'incomplete' if incomplete else row.status,
            'can_resume':row.status in {'active','question_retry'} or incomplete,
            'provider':llm.name,'answered':len(state.get('history',[])),
            'question_limit':state.get('question_limit',6),'remaining_seconds':None,
            'generation_error':state.get('generation_error',''),
            'current_question':{k:current[k] for k in ['id','text','competency']} if current else None,
            'feedback':None if incomplete else state.get('feedback')}

    def prematurely_completed(row):
        return (row.status=='completed' and len(row.state.get('history',[]))<6
                and row.state.get('termination_reason') in {'deadline','last_competency_reached'})

    def report_for(row,db):
        artifact_id=row.state.get('artifact_id')
        if artifact_id:return db.get(Artifact,artifact_id)
        question=row.state.get('current_question') or {}
        for source in question.get('sources',[]):
            chunk=db.get(Chunk,source['id'])
            if chunk and chunk.project_id==row.project_id:return db.get(Artifact,chunk.artifact_id)
        return None

    def resume_row(row,db):
        artifact=report_for(row,db)
        if artifact and not row.state.get('artifact_id'):
            row.state={**row.state,'artifact_id':artifact.id}
        row.state=controller.resume(row.state)
        row.status=row.state['status']

    @app.get('/api/health')
    def health():
        return {'status': 'ok', 'provider': llm.name, 'demo_mode': os.getenv('DEMO_MODE', 'true') == 'true',
                'retrieval_debug_enabled': os.getenv('RETRIEVAL_DEBUG_ENABLED', 'false') == 'true'}

    @app.get('/api/app-config')
    def app_config():
        mode=os.getenv('AUTH_MODE','password')
        if mode == 'cognito':
            return {'auth_mode':'cognito','cognito':{
                'domain':os.getenv('COGNITO_DOMAIN','').removeprefix('https://').rstrip('/'),
                'client_id':os.getenv('COGNITO_CLIENT_ID',''),
                'redirect_uri':os.getenv('COGNITO_REDIRECT_URI','https://auto-defense.demo-webapp.com/')
            }}
        return {'auth_mode':mode if mode in {'local_identity','password'} else 'password'}

    @app.get('/api/auth/me')
    def me(user=Depends(authenticated)):
        with Session() as db:
            consented=db.get(Consent,user.id) is not None
        return {'id': user.id, 'name': user.name, 'role': user.role,'email':user.email,'consented':consented}

    @app.post('/api/auth/logout')
    def logout(authorization: str = Header(default=''), user=Depends(authenticated)):
        with Session.begin() as db:
            db.delete(db.get(AuthSession, hashlib.sha256(authorization.removeprefix('Bearer ').encode()).hexdigest()))
        return {'ok': True}

    @app.get('/api/projects')
    def projects(user=Depends(authenticated)):
        if user.role!='student': raise HTTPException(403,'Student access only.')
        with Session() as db:
            rows = db.scalars(select(Project)).all()
            return [{'id': p.id, 'title': p.title,
                     'artifact_count': len(db.scalars(select(Artifact).where(Artifact.project_id == p.id)).all())}
                    for p in rows if p.student_id == user.id]

    @app.get('/api/projects/{project_id}')
    def get_project(project_id: str, user=Depends(authenticated)):
        with Session() as db:
            p = project_access(db, project_id, user)
            artifacts = db.scalars(select(Artifact).where(Artifact.project_id == p.id)).all()
            return {'id': p.id, 'title': p.title,
                    'artifacts': [{'id': a.id, 'filename': a.filename} for a in artifacts], 'chunks': chunks_for(p.id)}

    @app.post('/api/projects/{project_id}/artifacts', status_code=201)
    async def upload(project_id: str, file: UploadFile = File(...), user=Depends(authenticated)):
        with Session() as db:
            project_access(db, project_id, user)
        from .voice_models import Consent
        with Session() as db:
            if user.role == 'student' and not db.get(Consent,user.id):
                raise HTTPException(403,'Accept the synthetic-data notice before uploading.')
        content = await file.read(10*1024*1024+1)
        filename = (file.filename or 'artifact').replace('\\', '/').split('/')[-1][:160]
        from starlette.concurrency import run_in_threadpool
        chunking_profile = os.getenv('CHUNKING_PROFILE','baseline')
        if chunking_profile not in {'baseline','small','large'}:
            raise HTTPException(422,'Unknown experimental chunking profile.')
        try:
            records = await run_in_threadpool(extract_records, filename, content, chunking_profile)
            spans=[(r['source'],r['raw_text']) for r in records]
            inspection = await run_in_threadpool(inspect_document, filename, content)
            inspection.update(chunk_count=len(spans),chunking_profile=chunking_profile)
        except ValueError as exc:
            pipeline.failure(project_id, 'upload', 'extraction', filename, 'extraction_rejected')
            raise HTTPException(422, str(exc)) from exc
        digest = hashlib.sha256(content).hexdigest()
        # Offload PDF parsing/provider work from the async request loop.
        def index():
            with mutation_lock, Session.begin() as db:
                p = project_access(db, project_id, user)
                expected = os.getenv('LLM_PROVIDER', 'test') + ':' + os.getenv('OPENAI_EMBEDDING_MODEL', 'text-embedding-3-small')
                if p.embedding_provider and p.embedding_provider != expected:
                    raise HTTPException(409, 'Embedding provider changed. Create a new project for this provider.')
                duplicate=db.scalar(select(Artifact).where(Artifact.project_id == project_id, Artifact.digest == digest))
                if duplicate:
                    chunks=list(db.scalars(select(Chunk).where(Chunk.project_id==project_id,Chunk.artifact_id==duplicate.id)))
                    return {'id':duplicate.id,'chunks':len(chunks),'reused':True}
                artifact = Artifact(id=uid(), project_id=project_id, filename=filename, digest=digest, content=content, extraction=inspection)
                embeddings = llm.embed([r['text'] for r in records])
                db.add(artifact)
                db.flush()
                evidence = []
                for index, ((source, passage), embedding) in enumerate(zip(spans, embeddings, strict=True)):
                    chunk = Chunk(id=uid(), project_id=project_id, artifact_id=artifact.id, source=source, text=passage,
                                  embedding=validate_embedding(embedding), details={'chunk_index': index,
                                  'location': source_location(source), 'embedding': pipeline.descriptor(),
                                  'normalization':records[index]['normalization'],
                                  'chunking_profile':chunking_profile,
                                  'token_estimate': token_estimate(passage)})
                    db.add(chunk)
                    evidence.append({'id': chunk.id, 'source': source, 'text': records[index]['text']})
                # Whole-paper analysis runs when an interview question is prepared.
                # Upload only extracts, chunks, and embeds the report.
                artifact.extraction=inspection
                p.profile={}
                p.embedding_provider = expected
                return {'id': artifact.id, 'chunks': len(evidence), 'reused':False}
        try:
            with capture_calls(False) as traces:
                result=await run_in_threadpool(index)
            # Preserve the existing PostgreSQL artifact while keeping a byte-identical
            # copy on the runtime volume for local and EC2 deployments.
            await run_in_threadpool(store_project_document, project_id, digest, content)
            return {**result,'provider_trace':traces}
        except HTTPException:
            raise
        except Exception as exc:
            pipeline.failure(project_id, 'upload', 'indexing', filename, 'indexing_failed')
            logger.exception('Ingestion failed')
            raise HTTPException(502, 'Indexing failed; no partial artifact was saved. Check provider configuration and retry.') from exc

    @app.get('/api/projects/{project_id}/search')
    def search(project_id: str, q: str = '', user=Depends(authenticated)):
        if not 1 <= len(q) <= 2000:
            raise HTTPException(422, 'Search query must contain 1–2000 characters.')
        with Session() as db:
            project_access(db, project_id, user)
        return {'evidence': retrieve(project_id, q)}

    @app.get('/api/interviews')
    def interviews(user=Depends(authenticated)):
        if user.role!='student': raise HTTPException(403,'Student access only.')
        with Session() as db:
            rows = db.scalars(select(Interview).order_by(Interview.created_at.desc())).all()
            result = []
            for row in rows:
                p = db.get(Project, row.project_id)
                if row.student_id == user.id:
                    normalize_question_retry(row)
                    incomplete=prematurely_completed(row)
                    result.append({'id': row.id, 'project_id': p.id, 'project_title': p.title,
                        'status':'incomplete' if incomplete else row.status,'can_resume':row.status in {'active','question_retry'} or incomplete,
                        'question_limit':6,'turns': len(row.state['history']), 'reflected': bool(db.scalar(select(Reflection).where(Reflection.interview_id == row.id)))})
            return result

    @app.post('/api/projects/{project_id}/interviews', status_code=201)
    def start(project_id: str, artifact_id:str|None=None, user=Depends(authenticated)):
        if user.role != 'student':
            raise HTTPException(403, 'Use the student identity to practice.')
        try:
            with mutation_lock, Session.begin() as db:
                p = project_access(db, project_id, user)
                reports=list(db.scalars(select(Artifact).where(Artifact.project_id==p.id)))
                if not artifact_id and len(reports)==1:artifact_id=reports[0].id
                artifact=next((a for a in reports if a.id==artifact_id),None)
                if not artifact:raise HTTPException(422,'Choose and upload the report for this assessment first.')
                prior = db.scalars(select(Interview).where(Interview.project_id == p.id, Interview.student_id == user.id).order_by(Interview.created_at.desc())).all()
                prior=[r for r in prior if (report_for(r,db) and report_for(r,db).id==artifact.id)]
                active = next((r for r in prior if r.status!='completed' and not prematurely_completed(r)), None)
                if active:
                    normalize_question_retry(active)
                    if active.status!='active':
                        resume_row(active,db)
                    return public_interview(active,db,user)
                incomplete=next((r for r in prior if prematurely_completed(r)),None)
                if incomplete:
                    resume_row(incomplete,db)
                    return public_interview(incomplete,db,user)
                row = Interview(id=uid(), project_id=p.id, student_id=user.id, status='active', state={})
                with capture_calls(False) as traces:
                    state = controller.start(row.id,p.id,user.id,artifact_id=artifact.id)
                from .validation_metadata import runtime_metadata
                row.state = {**state,'run_metadata':runtime_metadata(llm),
                    'provider_trace':[{'stage':'start','calls':traces}],'question_generated_at':time.time()}
                row.status=state['status']
                db.add(row)
                db.flush()
                return public_interview(row, db, user)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.get('/api/interviews/{interview_id}')
    def get_interview(interview_id: str, user=Depends(authenticated)):
        with mutation_lock,Session.begin() as db:
            row=interview_access(db, interview_id, user)
            return public_interview(row,db,user)

    @app.post('/api/interviews/{interview_id}/resume')
    def resume_interview(interview_id:str,user=Depends(authenticated)):
        if user.role!='student':raise HTTPException(403,'Only the student may resume this assessment.')
        with mutation_lock,Session.begin() as db:
            row=interview_access(db,interview_id,user)
            normalize_question_retry(row)
            if row.status not in {'active','question_retry'} and not prematurely_completed(row):
                raise HTTPException(409,'This assessment cannot be resumed.')
            resume_row(row,db)
            return public_interview(row,db,user)

    install_voice(app,Session,authenticated,interview_access,project_access,controller,public_interview,mutation_lock)

    static = Path(__file__).resolve().parent.parent / 'frontend' / 'dist'
    if static.exists():
        class SPAFiles(StaticFiles):
            async def get_response(self, path, scope):
                try:
                    return await super().get_response(path, scope)
                except StarletteHTTPException as exc:
                    if exc.status_code == 404 and not path.startswith('api/') and '.' not in Path(path).name:
                        return await super().get_response('index.html', scope)
                    raise
        app.mount('/', SPAFiles(directory=static, html=True), name='web')
    return app
