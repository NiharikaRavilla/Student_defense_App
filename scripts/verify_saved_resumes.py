"""Check legacy resumes on a disposable SQLite backup, never the live records."""
import hashlib
from contextlib import closing
import os
from pathlib import Path
import secrets
import sqlite3
import tempfile
import time

from fastapi.testclient import TestClient
from sqlalchemy import select


def main():
    with tempfile.TemporaryDirectory(prefix='verify-resumes-') as directory:
        target=Path(directory)/'copy.db'
        with closing(sqlite3.connect('file:runtime/student-defense.db?mode=ro',uri=True)) as source:
            with closing(sqlite3.connect(target)) as destination:source.backup(destination)
        os.environ.update(LLM_PROVIDER='test',STT_PROVIDER='synthetic',SYNTHETIC_ONLY='true',
                          DEMO_MODE='true',ALLOW_EXTERNAL_PROCESSING='false',
                          AUDIO_STORAGE_PATH=str(Path(directory)/'audio'))
        from backend.main import create_app
        from backend.db import AuthSession,Interview
        app=create_app(f'sqlite:///{target.as_posix()}')
        engine=app.state.Session.kw['bind']
        failures=[];checked=0
        try:
            with TestClient(app,headers={'X-Requested-With':'defense-studio'}) as client:
                with app.state.Session() as db:
                    cases=[(r.id,r.student_id) for r in db.scalars(select(Interview))
                        if r.status=='active' or (r.status=='completed' and len(r.state.get('history',[]))<6
                            and r.state.get('termination_reason') in {'deadline','last_competency_reached'})]
                for sid,student in cases:
                    token=secrets.token_urlsafe(32)
                    with app.state.Session.begin() as db:
                        db.add(AuthSession(token_hash=hashlib.sha256(token.encode()).hexdigest(),user_id=student,expires_at=time.time()+300))
                    try:
                        response=client.post(f'/api/interviews/{sid}/resume',headers={'Authorization':f'Bearer {token}'})
                        assert response.status_code==200, f'HTTP {response.status_code}'
                        print(sid,response.json()['status'],response.json()['answered'])
                    except Exception as exc:
                        failures.append((sid,type(exc).__name__,str(exc)))
                    checked+=1
        finally:engine.dispose()
        print(f'Checked {checked} resumes on a disposable copy; {len(failures)} failures. Live records untouched.')
        for failure in failures:print(failure)
        if failures:raise SystemExit(1)


if __name__=='__main__':main()
