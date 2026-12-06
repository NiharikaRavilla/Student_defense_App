import pymupdf
from sqlalchemy import event, select

from backend.db import Artifact, Chunk, Project
from test_voice import app_case


def test_large_upload_reads_existing_evidence_without_locking_itself(app_case):
    client, app, _, _ = app_case
    engine = app.state.Session.kw['bind']

    # Force a writer's cache to spill under rollback journaling. A separate
    # reader opened during the write would block, even within the same process.
    def small_cache(connection, *_):
        connection.execute('PRAGMA cache_size=10')
        connection.execute('PRAGMA busy_timeout=100')

    event.listen(engine, 'checkout', small_cache)
    with engine.connect() as connection:
        assert connection.exec_driver_sql('PRAGMA journal_mode').scalar() == 'delete'

    contents = []
    for number in (1, 2):
        with pymupdf.open() as document:
            page = document.new_page()
            page.insert_text((40, 60), f'We propose Vector Negation method {number} to reduce language model bias.')
            document.set_metadata({'subject': 'x' * 150_000})
            contents.append(document.tobytes())
        response = client.post('/api/projects/assigned-project/artifacts', files={
            'file': (f'report-{number}.pdf', contents[-1], 'application/pdf'),
        })
        assert response.status_code == 201, response.text
        with app.state.Session() as db:
            artifacts = list(db.scalars(select(Artifact).where(Artifact.project_id == 'assigned-project')))
            chunks = list(db.scalars(select(Chunk).where(Chunk.project_id == 'assigned-project')))
            assert len(artifacts) == number
            assert {artifact.content for artifact in artifacts} == set(contents)
            assert len(chunks) == number
            assert len({chunk.id for chunk in chunks}) == number
            profile = db.get(Project, 'assigned-project').profile
            assert profile
