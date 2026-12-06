import hashlib
import time
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from backend.main import create_app
from backend.db import AuthSession, Interview
from backend.voice_models import VoiceTurn, AccessEvent
from scripts.fixtures import tone

H={'X-Requested-With':'defense-studio'}

@pytest.fixture
def app_case(tmp_path,monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER','test');monkeypatch.setenv('STT_PROVIDER','synthetic');monkeypatch.setenv('SYNTHETIC_ONLY','true');monkeypatch.setenv('DEMO_MODE','true');monkeypatch.setenv('AUDIO_STORAGE_PATH',str(tmp_path/'audio'))
    url=f'sqlite:///{(tmp_path/"voice.db").as_posix()}'
    app=create_app(url)
    with TestClient(app,headers=H) as c:
        def login(role='student'):
            result=c.post('/api/auth/login',json={'username':role,'password':'StudentDemo!2026' if role=='student' else 'FacultyDemo!2026'})
            assert result.status_code==200,result.text
            return result
        login();assert c.post('/api/voice/consent',json={'accepted':True}).status_code==200
        yield c,app,url,login

def start(c):
    r=c.post('/api/projects/assigned-project/artifacts',files={'file':('report.md',Path('examples/synthetic_nlp_report.md').read_bytes(),'text/markdown')})
    assert r.status_code==201,r.text
    r=c.post('/api/projects/assigned-project/interviews');assert r.status_code==201,r.text
    return r.json()

def upload(c,s,marker=2400,key='voice-request-one'):
    r=c.post(f'/api/voice/sessions/{s["id"]}/audio',data={'question_id':s['current_question']['id'],'request_id':key,'playback':'{"provider":"fake-tts","speech_completed":true}'},files={'file':('answer.wav',tone(marker),'audio/wav')})
    assert r.status_code==201,r.text
    return r.json()

def test_complete_voice_defense(app_case):
    c,app,_,login=app_case;s=start(c);sid=s['id'];count=0;first=None
    while s['status']=='active':
        assert count<8
        assert 'evaluation' not in s and 'history' not in s
        assert set(s['current_question'])=={'id','text','competency'}
        turn=upload(c,s,1200 if count==0 else 2400,f'voice-request-{count:02}')
        if first is None:first=turn
        with app.state.Session() as db:
            saved=db.get(VoiceTurn,turn['id']);assert saved.status=='uploaded';assert not saved.transcript
            assert app.state.voice_store.get(saved.storage_key)==tone(1200 if count==0 else 2400)
        r=c.post(f'/api/voice/turns/{turn["id"]}/process');assert r.status_code==200,r.text
        assert r.json()['transcript'] and 'result' not in r.json()
        s=c.get(f'/api/interviews/{sid}').json();count+=1
        if count==1:
            with app.state.Session() as db:assert db.get(VoiceTurn,turn['id']).result['follow_up_decision']=='CLARIFY'
    assert s['status']=='completed'
    login('instructor')
    turns=c.get(f'/api/voice/sessions/{sid}/turns').json()
    assert len(turns)==count and turns[0]['result']['evaluation']
    assert turns[0]['question_context']['sources']
    assert c.get(f'/api/voice/turns/{first["id"]}/audio').status_code==200
    assert c.post(f'/api/voice/turns/{first["id"]}/flag',json={'reason':'Check transcription against the audio.'}).status_code==200
    with app.state.Session() as db:assert db.scalar(select(AccessEvent).where(AccessEvent.action=='audio_accessed'))

def test_retry_idempotency_and_restart(app_case,monkeypatch):
    c,app,url,_=app_case;s=start(c);t=upload(c,s)
    assert upload(c,s)['id']==t['id']
    r=c.post(f'/api/voice/sessions/{s["id"]}/audio',data={'question_id':s['current_question']['id'],'request_id':'voice-request-one'},files={'file':('x.wav',tone(1200),'audio/wav')});assert r.status_code==409
    # New app/process sees the uploaded audio and resumes processing.
    with TestClient(create_app(url),headers=H,cookies=dict(c.cookies)) as restarted:
        r=restarted.post(f'/api/voice/turns/{t["id"]}/process');assert r.status_code==200,r.text
        r=restarted.post(f'/api/voice/turns/{t["id"]}/process');assert r.status_code==200
        with app.state.Session() as db:assert len(db.get(Interview,s['id']).state['history'])==1

def test_transcription_failure_keeps_audio(app_case):
    c,app,_,_=app_case;s=start(c);t=upload(c,s,marker=999)
    r=c.post(f'/api/voice/turns/{t["id"]}/process');assert r.status_code==422
    with app.state.Session() as db:
        row=db.get(VoiceTurn,t['id']);assert row.status=='transcription_failed';assert app.state.voice_store.get(row.storage_key)
        assert db.get(Interview,s['id']).state['history']==[]

def test_evaluation_failure_preserves_transcript(app_case,monkeypatch):
    from backend.engine import InterviewEngine
    c,app,_,_=app_case;s=start(c);t=upload(c,s)
    original=InterviewEngine.answer
    def fail(*args):raise RuntimeError('Synthetic evaluator outage')
    monkeypatch.setattr(InterviewEngine,'answer',fail)
    assert c.post(f'/api/voice/turns/{t["id"]}/process').status_code==502
    with app.state.Session() as db:
        row=db.get(VoiceTurn,t['id']);assert row.transcript;assert row.status=='evaluation_failed'
    monkeypatch.setattr(InterviewEngine,'answer',original)
    assert c.post(f'/api/voice/turns/{t["id"]}/process').status_code==200

def test_access_and_no_written_answers(app_case):
    c,app,_,login=app_case;s=start(c);t=upload(c,s)
    assert c.post('/api/auth/demo/student').status_code in {404,405}
    assert c.post(f'/api/interviews/{s["id"]}/answers',json={'text':'typed response','request_id':'bad-written','question_id':s['current_question']['id']}).status_code in {404,405}
    with app.state.Session.begin() as db:db.add(AuthSession(token_hash=hashlib.sha256(b'other-token').hexdigest(),user_id='other',expires_at=time.time()+1000))
    assert c.get(f'/api/voice/turns/{t["id"]}/audio',headers={'Authorization':'Bearer other-token'}).status_code==403
    assert c.get(f'/api/voice/sessions/{s["id"]}/turns',headers={'Authorization':'Bearer other-token'}).status_code==403
    assert c.get('/runtime/private-audio/x').status_code==404
    assert c.post('/api/voice/consent',json={'accepted':True},headers={'X-Requested-With':'bad'}).status_code==403
    login('instructor');assert c.post(f'/api/voice/turns/{t["id"]}/process').status_code==403
    assert c.delete(f'/api/voice/turns/{t["id"]}/audio').status_code==200
    assert c.get(f'/api/voice/turns/{t["id"]}/audio').status_code==410

def test_bad_audio_and_consent(app_case):
    c,app,_,_=app_case;s=start(c)
    for content,mime in [(b'not audio','audio/wav'),(b'code','application/octet-stream')]:
        r=c.post(f'/api/voice/sessions/{s["id"]}/audio',data={'question_id':s['current_question']['id'],'request_id':'invalid-audio'},files={'file':('answer',content,mime)});assert r.status_code==422

def test_original_database_blocked():
    with pytest.raises(RuntimeError,match='original Code'):
        create_app('sqlite:///'+str((Path.cwd().parent/'Code/data/align.db').resolve()))

def test_migrations(tmp_path,monkeypatch):
    from alembic.config import Config
    from alembic import command
    from alembic.migration import MigrationContext
    from alembic.autogenerate import compare_metadata
    from sqlalchemy import create_engine
    from backend.db import Base
    url=f'sqlite:///{(tmp_path/"migration.db").as_posix()}';monkeypatch.setenv('DATABASE_URL',url)
    command.upgrade(Config('alembic.ini'),'head')
    with create_engine(url).connect() as connection:assert compare_metadata(MigrationContext.configure(connection),Base.metadata)==[]

def test_consent_required_and_cookie_security(app_case):
    from backend.voice_models import Consent
    c,app,_,login=app_case
    response=login();assert 'HttpOnly' in response.headers['set-cookie'] and 'SameSite=strict' in response.headers['set-cookie']
    s=start(c)
    with app.state.Session.begin() as db:db.delete(db.get(Consent,'student'))
    r=c.post(f'/api/voice/sessions/{s["id"]}/audio',data={'question_id':s['current_question']['id'],'request_id':'missing-consent'},files={'file':('x.wav',tone(),'audio/wav')})
    assert r.status_code==403
    assert c.post('/api/voice/consent',json={'accepted':False}).status_code==422
