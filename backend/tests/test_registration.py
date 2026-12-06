from pathlib import Path
from fastapi.testclient import TestClient
from sqlalchemy import select
from backend.db import User
from backend.voice_models import Credential
from backend.main import create_app
from scripts.fixtures import tone
from test_voice import app_case,H

def register(c,username,password='my chosen password'):
    return c.post('/api/auth/register',json={'username':username,'password':password,'confirm_password':password})

def test_registration_password_and_returning_login(app_case):
    c,app,url,_=app_case
    r=register(c,'  TestASU42  ');assert r.status_code==201,r.text
    assert r.json()=={'id':'testasu42','name':'testasu42','role':'student'}
    assert c.get('/api/auth/me').json()['id']=='testasu42'
    with app.state.Session() as db:
        stored=db.get(Credential,'testasu42').password_hash
        assert stored!='my chosen password' and 'my chosen password' not in stored
    c.post('/api/voice/logout')
    assert c.post('/api/auth/login',json={'username':'TESTASU42','password':'incorrect'}).status_code==401
    assert c.post('/api/auth/login',json={'username':'TESTASU42','password':'my chosen password'}).status_code==200
    with TestClient(create_app(url),headers=H) as restarted:
        assert restarted.post('/api/auth/login',json={'username':'testasu42','password':'my chosen password'}).status_code==200

def test_duplicate_id_does_not_reset_password_or_grant_faculty(app_case):
    c,app,_,_=app_case
    assert register(c,'1234567890','x').status_code==201
    assert register(c,'1234567890','replacement').status_code==409
    assert c.post('/api/auth/register',json={'username':'facultycopy','password':'p','confirm_password':'p','role':'instructor'}).status_code==422
    assert register(c,'instructor','newpassword').status_code==409
    assert c.post('/api/auth/register',json={'username':'someone','password':'p','confirm_password':'q'}).status_code==422
    c.post('/api/voice/logout')
    assert c.post('/api/auth/login',json={'username':'1234567890','password':'x'}).status_code==200
    assert c.get('/api/auth/me').json()['role']=='student'

def test_new_students_have_isolated_workspaces_and_voice_access(app_case):
    c,app,_,login=app_case
    assert register(c,'test-student-a').status_code==201
    projects=c.get('/api/projects').json();assert len(projects)==1
    pid=projects[0]['id'];assert pid!='assigned-project'
    assert c.get('/api/projects/assigned-project').status_code==403
    c.post('/api/voice/consent',json={'accepted':True})
    result=c.post(f'/api/projects/{pid}/artifacts',files={'file':('report.md',Path('examples/synthetic_nlp_report.md').read_bytes(),'text/markdown')})
    assert result.status_code==201,result.text
    s=c.post(f'/api/projects/{pid}/interviews').json()
    result=c.post(f'/api/voice/sessions/{s["id"]}/audio',data={'question_id':s['current_question']['id'],'request_id':'new-account-audio'},files={'file':('a.wav',tone(),'audio/wav')})
    assert result.status_code==201,result.text
    tid=result.json()['id'];assert c.post(f'/api/voice/turns/{tid}/process').status_code==200
    assert register(c,'test-student-b').status_code==201
    assert len(c.get('/api/projects').json())==1
    assert c.get(f'/api/projects/{pid}').status_code==403
    assert c.get(f'/api/voice/turns/{tid}/audio').status_code==403
    login('instructor');assert c.get(f'/api/projects/{pid}').status_code==200
