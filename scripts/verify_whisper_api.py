"""Optional local STT smoke check using the already downloaded public speech sample.

No network or paid inference. Uses a dedicated validation database/storage inside this app.
"""
import io,json,os,wave
from pathlib import Path
from fastapi.testclient import TestClient
from faster_whisper.audio import decode_audio

def main():
    root=Path(__file__).resolve().parents[1];os.chdir(root)
    source=root/'runtime/public-speech-validation.flac'
    if not source.exists():raise SystemExit('Download an approved public speech fixture first; no automatic network request here.')
    os.environ.update(LLM_PROVIDER='test',STT_PROVIDER='whisper',SYNTHETIC_ONLY='true',DEMO_MODE='true',AUDIO_STORAGE_PATH=str(root/'runtime/whisper-validation-audio'))
    from backend.main import create_app
    samples=decode_audio(str(source),sampling_rate=16000)
    buf=io.BytesIO()
    with wave.open(buf,'wb') as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000);w.writeframes((samples*32767).astype('int16').tobytes())
    with TestClient(create_app('sqlite:///'+str(root/'runtime/whisper-api-validation.db')),headers={'X-Requested-With':'defense-studio'}) as c:
        def call(method,path,**kw):
            r=c.request(method,'/api'+path,**kw);r.raise_for_status();return r.json()
        from dotenv import dotenv_values
        cfg=dotenv_values(root/'.env')
        call('POST','/auth/login',json={'username':'instructor','password':cfg.get('FACULTY_PASSWORD','FacultyDemo!2026')})
        project=call('POST','/projects',json={'title':'Public speech sample · isolated STT validation'})
        call('POST','/voice/logout');call('POST','/auth/login',json={'username':'student','password':cfg.get('STUDENT_PASSWORD','StudentDemo!2026')})
        call('POST','/voice/consent',json={'accepted':True})
        call('POST',f'/projects/{project["id"]}/artifacts',files={'file':('synthetic.md',(root/'examples/synthetic_nlp_report.md').read_bytes(),'text/markdown')})
        session=call('POST',f'/projects/{project["id"]}/interviews')
        turn=call('POST',f'/voice/sessions/{session["id"]}/audio',data={'question_id':session['current_question']['id'],'request_id':'whisper-public-validation-'+session['id']},files={'file':('public.wav',buf.getvalue(),'audio/wav')})
        result=call('POST',f'/voice/turns/{turn["id"]}/process')
        assert result['status']=='completed' and 'country' in result['transcript'].lower()
        assert result['stt_provider']=='faster-whisper-local'
        (root/'runtime/whisper-api-validation.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
        print('PASS: real local Whisper -> stored original transcript -> evaluator -> adaptive next question. No paid API calls.')

if __name__=='__main__':main()
