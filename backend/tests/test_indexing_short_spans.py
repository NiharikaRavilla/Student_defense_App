import math
import pytest
import pymupdf
from sqlalchemy import select
from backend.db import Artifact,Chunk
from backend.documents import local_embedding,extract_records
from backend.retrieval import validate_embedding
from backend.project_text import normalize_source
from test_voice import app_case

@pytest.mark.parametrize('span',['1','X','Σ','B = UΣV⊤ (1)','(','r (2)'])
def test_short_pdf_spans_have_valid_test_vectors(span):
    vector=local_embedding(span)
    assert len(vector)==256 and any(vector)
    assert math.isclose(sum(v*v for v in vector),1,abs_tol=1e-9)
    assert validate_embedding(vector)==vector

def test_real_zero_vectors_still_fail_validation():
    with pytest.raises(ValueError,match='zero embedding'):validate_embedding([0.0]*256)

def test_control_characters_do_not_become_embedding_only_chunks():
    normalized=normalize_source('\x01')
    assert normalized['text']=='' and normalized['offset_map']==[]

def test_upload_with_page_numbers_and_equations_indexes_atomically(app_case):
    c,app,_,_=app_case
    doc=pymupdf.open();p=doc.new_page()
    p.insert_text((40,60),'We propose Contrastive Token Editing to reduce bias in language models.')
    p.insert_text((40,120),'B = U V (1)')
    p.insert_text((300,800),'1')
    data=doc.tobytes();r=c.post('/api/projects/assigned-project/artifacts',files={'file':('equations.pdf',data,'application/pdf')})
    assert r.status_code==201,r.text
    assert r.json()['chunks']>=3
    with app.state.Session() as db:
        artifacts=list(db.scalars(select(Artifact).where(Artifact.project_id=='assigned-project')))
        assert len(artifacts)==1 and artifacts[0].content==data
        chunks=list(db.scalars(select(Chunk).where(Chunk.project_id=='assigned-project')))
        assert any(c.text=='1' for c in chunks)
        assert all(any(c.embedding) for c in chunks)
    # Standalone numbers remain stored, but cannot become a passage-analysis question.
    session=c.post('/api/projects/assigned-project/interviews').json()
    assert session['status']=='active' and 'Contrastive Token Editing' in session['current_question']['text']
