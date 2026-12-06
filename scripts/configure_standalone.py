"""Apply standalone-only changes to the copied API. Original Code is never opened for writing."""
from pathlib import Path
root=Path(__file__).resolve().parents[1]
p=root/'backend/main.py'
s=p.read_text(encoding='utf-8')
s=s.replace('load_dotenv()','load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=False)')
s=s.replace("Path('data').mkdir(exist_ok=True)","""Path('runtime').mkdir(exist_ok=True)
    if os.getenv('SYNTHETIC_ONLY','true') != 'true':
        raise RuntimeError('Real student collection is disabled pending Dr. Gupta, IRB, security and deployment approval.')
    from .voice_models import VoiceTurn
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
    database_url = configured_url""")
s=s.replace('        yield\n','''        with Session.begin() as db:
            seed_credentials(db)
            if not db.scalar(select(Project)):
                db.add(Project(id='assigned-project',title='NLP project defense · synthetic assignment',course_id='demo',student_id='student',rubric=[c.model_dump() for c in DEFAULT_RUBRIC],profile={}))
        yield
''')
s=s.replace('    def public_interview(row, db):','    def public_interview(row, db, user):')
s=s.replace('        state = row.state\n        reflection', '''        state = row.state
        if user.role == 'student':
            current = state.get('current_question') if row.status == 'active' else None
            return {'id':row.id,'project_id':row.project_id,'status':row.status,
                'provider':llm.name,'answered':len(state['history']),'question_limit':state['question_limit'],
                'remaining_seconds':max(0,int(1200-(time.time()-state['started_at']))),
                'current_question':{k:current[k] for k in ['id','text','competency']} if current else None}
        reflection''')
s=s.replace('public_interview(active, db)','public_interview(active, db, user)').replace('public_interview(row, db)','public_interview(row, db, user)').replace('public_interview(interview_access(db, interview_id, user), db)','public_interview(interview_access(db, interview_id, user), db, user)')
# Remove public role switching, written-answer endpoints, reflections and manual termination.
start=s.index("    @app.post('/api/auth/demo/{role}')")
end=s.index("    @app.get('/api/auth/me')",start)
s=s[:start]+s[end:]
start=s.index("    @app.post('/api/interviews/{interview_id}/answers')")
end=s.index('    install_debugger(',start)
s=s[:start]+s[end:]
s=s.replace("async def upload(project_id: str, file: UploadFile = File(...), user=Depends(instructor)):","async def upload(project_id: str, file: UploadFile = File(...), user=Depends(authenticated)):")
# Students must consent to identifiable media processing, even in the synthetic demonstration.
s=s.replace("        content = await file.read", """        from .voice_models import Consent
        with Session() as db:
            if user.role == 'student' and not db.get(Consent,user.id):
                raise HTTPException(403,'Accept the synthetic-data notice before uploading.')
        content = await file.read""")
s=s.replace("    static = Path(__file__)","    install_voice(app,Session,authenticated,instructor,interview_access,project_access,controller,public_interview,mutation_lock)\n\n    static = Path(__file__)")
p.write_text(s,encoding='utf-8')
p=root/'backend/db.py'
s=p.read_text(encoding='utf-8').replace('sqlite:///./data/align.db','sqlite:///./runtime/student-defense.db')
p.write_text(s,encoding='utf-8')
p=root/'migrations/env.py'
s=p.read_text(encoding='utf-8').replace('from backend.db import Base','from backend.db import Base\nimport backend.voice_models').replace('sqlite:///./data/align.db','sqlite:///./runtime/student-defense.db').replace("Path('data')","Path('runtime')")
p.write_text(s,encoding='utf-8')
print('Configured standalone copy; no writes to Code.')
