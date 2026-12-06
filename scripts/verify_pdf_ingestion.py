"""Upload a local PDF into a disposable database using only the test provider."""
import os
import sys
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select


def main():
    report = Path(sys.argv[1])
    content = report.read_bytes()
    with tempfile.TemporaryDirectory(prefix='verify-ingestion-') as directory:
        os.environ.update(LLM_PROVIDER='test', STT_PROVIDER='synthetic',
                          SYNTHETIC_ONLY='true', DEMO_MODE='true',
                          ALLOW_EXTERNAL_PROCESSING='false',
                          AUDIO_STORAGE_PATH=str(Path(directory) / 'audio'))
        from backend.main import create_app
        from backend.db import Artifact, Chunk
        app = create_app(f'sqlite:///{(Path(directory) / "verify.db").as_posix()}')
        engine = app.state.Session.kw['bind']
        try:
            with TestClient(app, headers={'X-Requested-With': 'defense-studio'}) as client:
                response = client.post('/api/auth/login', json={
                    'username': 'student', 'password': 'StudentDemo!2026'})
                assert response.status_code == 200, response.text
                assert client.post('/api/voice/consent', json={'accepted': True}).status_code == 200
                endpoint = '/api/projects/assigned-project/artifacts'
                response = client.post(endpoint, files={'file': (report.name, content, 'application/pdf')})
                assert response.status_code == 201, response.text
                count = response.json()['chunks']
                assert count > 0
                with app.state.Session() as db:
                    artifacts = list(db.scalars(select(Artifact)))
                    assert len(artifacts) == 1 and artifacts[0].content == content
                    assert len(list(db.scalars(select(Chunk)))) == count
                duplicate = client.post(endpoint, files={'file': (report.name, content, 'application/pdf')})
                assert duplicate.status_code == 201 and duplicate.json()['id']==response.json()['id'], duplicate.text
                if '--assessment' in sys.argv:
                    from scripts.fixtures import tone
                    artifact_id=response.json()['id']
                    session=client.post('/api/projects/assigned-project/interviews',params={'artifact_id':artifact_id}).json()
                    for number in range(6):
                        assert session['status']=='active',f'Question {number+1}: {session["status"]}'
                        turn=client.post(f'/api/voice/sessions/{session["id"]}/audio',
                            data={'question_id':session['current_question']['id'],'request_id':f'validate-six-{number}'},
                            files={'file':('answer.wav',tone(2400),'audio/wav')})
                        assert turn.status_code==201,turn.text
                        result=client.post(f'/api/voice/turns/{turn.json()["id"]}/process')
                        assert result.status_code==200,result.text
                        session=client.get(f'/api/interviews/{session["id"]}').json()
                    assert session['status']=='completed' and session['answered']==6
                    print('PASS: exact PDF supports all six grounded questions; completion occurs only after six processed answers.')
                print(f'PASS: PDF upload HTTP 201; {count} chunks saved; original bytes preserved; selecting same file reuses its index. Test provider only; disposable database.')
        finally:
            engine.dispose()


if __name__ == '__main__':
    main()
