"""Real API + storage + graph demonstration using synthetic WAV/STT fixtures; no paid calls."""
import json,os
from pathlib import Path
from dotenv import load_dotenv
from fastapi.testclient import TestClient
from scripts.fixtures import tone

def main():
    root=Path(__file__).resolve().parents[1];os.chdir(root)
    load_dotenv(root/'.env')
    os.environ['LLM_PROVIDER']='test';os.environ['STT_PROVIDER']='synthetic'
    from backend.main import create_app
    with TestClient(create_app(),headers={'X-Requested-With':'defense-studio'}) as c:
        def call(method,path,**kw):
            r=c.request(method,'/api'+path,**kw);r.raise_for_status();return r.json()
        call('POST','/auth/login',json={'username':'instructor','password':os.getenv('FACULTY_PASSWORD','FacultyDemo!2026')})
        p=call('POST','/projects',json={'title':'Synthetic voice defense · fixture demonstration'})
        call('POST','/voice/logout')
        call('POST','/auth/login',json={'username':'student','password':os.getenv('STUDENT_PASSWORD','StudentDemo!2026')})
        call('POST','/voice/consent',json={'accepted':True})
        call('POST',f'/projects/{p["id"]}/artifacts',files={'file':('report.md',(root/'examples/synthetic_nlp_report.md').read_bytes(),'text/markdown')})
        session=call('POST',f'/projects/{p["id"]}/interviews');sid=session['id'];n=0
        while session['status']=='active':
            turn=call('POST',f'/voice/sessions/{sid}/audio',data={'question_id':session['current_question']['id'],'request_id':f'synthetic-voice-{sid}-{n:03}','playback':'{"provider":"fake-tts","speech_completed":true}'},files={'file':('answer.wav',tone(1200 if n==0 else 2400),'audio/wav')})
            call('POST',f'/voice/turns/{turn["id"]}/process');session=call('GET',f'/interviews/{sid}');n+=1
            assert n<10
        assert session['status']=='completed', 'Interview paused for faculty review instead of completing.'
        call('POST','/voice/logout');call('POST','/auth/login',json={'username':'instructor','password':os.getenv('FACULTY_PASSWORD','FacultyDemo!2026')})
        turns=call('GET',f'/voice/sessions/{sid}/turns')
        assert all(t['result']['evaluation'] for t in turns)
        (root/'runtime/synthetic-demo.json').write_text(json.dumps({'session_id':sid,'turns':turns},indent=2),encoding='utf-8')
        print(f'PASS: {n} synthetic WAV answers, stored privately, transcribed, evaluated, completed, and reviewed by faculty. Session: {sid}')

if __name__=='__main__':main()
