import copy
import json
from pathlib import Path
import pymupdf
import pytest
from sqlalchemy import select
from backend.db import Interview,Project,Chunk
from backend.documents import extract_records,source_location
from backend.project_text import normalize_source,complete_sentences,extractive_profile,PROFILE_PATTERNS
from backend.question_quality import validate_question,duplicate
from backend.providers import TestProvider as DeterministicProvider
from backend.engine import InterviewEngine
from backend.schemas import Question
from backend.sufficiency import GroundingOutput
from test_voice import app_case

METHOD='We propose Contrastive Token Editing to reduce social bias in language models. Our algorithm updates selected parameters using a contrastive objective. We compare Contrastive Token Editing against Gradient Ascent using a shared held-out split.'
SETUP='We train on 400 synthetic prompts and evaluate on 100 held-out prompts. We measure bias rate and perplexity. The synthetic bias rate decreases from 0.30 to 0.20, while perplexity rises from 12 to 14.'
LIMITS='Our evaluation excludes multilingual prompts. This limitation prevents a conclusion about multilingual generalization.'
EVIDENCE=[{'id':'method-source','source':'synthetic.md · lines 1–3','text':METHOD},{'id':'result-source','source':'synthetic.md · lines 4–6','text':SETUP},{'id':'limit-source','source':'synthetic.md · lines 7–8','text':LIMITS}]
RUBRIC=[{'id':'method','name':'Method justification','criteria':'Explain and justify the method and compare alternatives.','weight':1,'follow_up_limit':1}]

def engine(llm=None,evidence=None,rubric=None):
    evidence=EVIDENCE if evidence is None else evidence
    e=InterviewEngine(llm or DeterministicProvider(),lambda pid,q:evidence,project_context=lambda pid:extractive_profile(evidence))
    return e,e.start('synthetic-session','project','student',rubric or RUBRIC)

def test_pdf_hyphenation_and_exact_original_offsets():
    doc=pymupdf.open();page=doc.new_page()
    page.insert_text((45,60),'We propose Contrastive Token Editing to reduce bias in lan-\nguage models. Our parameter-\nefficient updates preserve utility.')
    data=doc.tobytes();raw=pymupdf.open(stream=data,filetype='pdf')[0].get_text()
    records=extract_records('synthetic.pdf',data)
    passage=next(r for r in records if 'language models' in r['text'])
    assert 'parameter-efficient' in passage['text'] and 'lan-\nguage' in passage['raw_text']
    loc=source_location(passage['source'])
    assert raw[loc['char_start']:loc['char_end']]==passage['raw_text']
    mapping=passage['normalization']['offset_map'];assert len(mapping)==len(passage['text'])
    at=passage['text'].index('language');assert passage['raw_text'][mapping[at]]=='l'

def test_sentence_chunk_boundaries_and_paragraphs():
    paragraph=' '.join([METHOD]*15)
    records=extract_records('long.md',(paragraph+'\n\n'+LIMITS).encode())
    assert len(records)>2
    for r in records:
        assert r['text'].endswith('.') and not r['text'].endswith('-')
        loc=source_location(r['source']);raw=(paragraph+'\n\n'+LIMITS)
        assert raw[loc['document_char_start']:loc['document_char_end']]==r['raw_text']

def test_structured_profile_uses_actual_source_statements():
    profile=extractive_profile(EVIDENCE)
    assert set(profile)==set(PROFILE_PATTERNS)
    for field in profile.values():
        if field['source_ids']:assert any(field['text'] in e['text'] for e in EVIDENCE if e['id'] in field['source_ids'])
    sparse=extractive_profile([EVIDENCE[0]])
    assert sparse['evaluation_metrics']['text'].startswith('Unknown')

def test_specific_method_question_no_source_dump():
    _,state=engine();q=state['current_question']
    assert q and q['quality_validation']['approved']
    assert 'Contrastive Token Editing' in q['text'] or 'Gradient Ascent' in q['text']
    assert 'Project passage' not in q['text'] and 'method justification' not in q['text'].lower()
    assert q['sources'] and q['grounding_review']['supported']

@pytest.mark.parametrize('bad',[
 'For method justification, explain a decision or claim in this passage? Project passage: broken lan-',
 'According to the retrieved chunk, how does Contrastive Token Editing work?',
 'How does Contrastive Token Editing work, and why was it selected?',
])
def test_leakage_and_multi_part_rejected(bad):
    q=Question(text=bad,source_ids=['method-source'])
    assert not validate_question(q,EVIDENCE,'method',{'method'},[])['approved']

def test_unsupported_factual_premise_never_reaches_student():
    class Unsupported(DeterministicProvider):
        def question(self,*args):return Question(text='Why did Contrastive Token Editing achieve 99.9 percent accuracy on ImageNet?',source_ids=['method-source'])
        def review_grounding(self,*args):return GroundingOutput(supported=False,rationale='Neither the dataset nor the score is reported.',quotes=[])
    _,state=engine(Unsupported())
    assert state['status']=='faculty_review' and state['current_question'] is None
    assert len(state['generation_audit'])<=4

def test_no_context_or_broken_fragments_stop_without_generic_fallback():
    for text in ['', 'Methods\nResults\nLimitations', 'efficient and precise method for debiasing lan-\nmodel to prefer any alternative token over a bi-']:
        e=[] if not text else [{'id':'broken','source':'broken.pdf · page 1','text':text}]
        _,state=engine(evidence=e)
        assert state['status']=='faculty_review' and state['current_question'] is None
        assert all(not a['generator_called'] for a in state['generation_audit'])

def test_near_duplicate_and_source_id_validation():
    _,state=engine();q=state['current_question'];candidate=Question(text=q['text'],source_ids=q['source_ids'])
    assert 'near_duplicate' in validate_question(candidate,EVIDENCE,'method',{'method'},[q])['errors']
    forged=Question(text='How does Contrastive Token Editing address your project goal?',source_ids=['not-a-source'])
    assert 'invalid_source_ids' in validate_question(forged,EVIDENCE,'method',{'method'},[])['errors']

def test_retry_retrieval_before_abstention():
    calls=[]
    def retrieve(pid,query):calls.append(query);return [] if len(calls)==1 else EVIDENCE
    e=InterviewEngine(DeterministicProvider(),retrieve,project_context=lambda pid:extractive_profile(EVIDENCE))
    state=e.start('s','p','student',RUBRIC)
    assert state['status']=='active' and state['current_question']['quality_validation']['approved']
    assert len(calls)==2

def test_pdf_ingestion_full_profile_and_legacy_question_guard(app_case):
    c,app,_,_=app_case
    doc=pymupdf.open();page=doc.new_page();page.insert_text((40,60),'We propose Contrastive Token Editing to reduce bias in lan-\nguage models.\nWe compare Gradient Ascent using the same held-out prompts.\nOur evaluation excludes multilingual prompts.')
    r=c.post('/api/projects/assigned-project/artifacts',files={'file':('quality.pdf',doc.tobytes(),'application/pdf')});assert r.status_code==201,r.text
    profile=r.json()['profile'];assert set(profile)==set(PROFILE_PATTERNS)
    s=c.post('/api/projects/assigned-project/interviews').json();assert s['status']=='active',s
    sid=s['id']
    with app.state.Session.begin() as db:
        row=db.get(Interview,sid);old=copy.deepcopy(row.state)
        old['current_question'].pop('quality_validation');old['current_question']['text']='For method justification, explain a decision or claim in this passage. Project passage: broken lan-'
        row.state=old
    visible=c.get(f'/api/interviews/{sid}').json();assert visible['current_question'] is None and visible['review_required']
    with app.state.Session() as db:
        flagged=db.get(Interview,sid);assert flagged.status=='faculty_review'
        assert flagged.state['generation_audit'][-1]['stage']=='legacy_question_quarantine'
    new=c.post('/api/projects/assigned-project/interviews').json();assert new['id']!=sid
    with app.state.Session() as db:
        archived=db.get(Interview,sid);assert archived.status=='faculty_review'
        assert 'Project passage:' in archived.state['current_question']['text']

def test_additional_context_is_project_scoped(app_case):
    c,app,_,login=app_case
    from test_voice import start
    s=start(c)
    context=app.state.retrieval.interview_evidence('assigned-project','method design decision')
    with app.state.Session() as db:
        allowed={x.id for x in db.scalars(select(Chunk).where(Chunk.project_id=='assigned-project'))}
    assert context and all(e['id'] in allowed and complete_sentences(e['text']) for e in context)

def test_grounding_judge_rejects_unsupported_comparative_claim():
    class UnsupportedComparison(DeterministicProvider):
        reviews=0
        def question(self,*args):return Question(text='Why did Contrastive Token Editing outperform Gradient Ascent?',source_ids=['method-source'])
        def review_grounding(self,*args):
            self.reviews+=1
            return GroundingOutput(supported=False,rationale='Comparison is reported, superiority is not.',quotes=[])
    provider=UnsupportedComparison();_,state=engine(provider)
    assert provider.reviews>0 and state['status']=='faculty_review' and state['current_question'] is None

def test_positive_model_judgment_without_source_quote_fails_closed():
    from backend.sufficiency import review_question
    class NoQuote(DeterministicProvider):
        def review_grounding(self,*args):return GroundingOutput(supported=True,rationale='Unsupported assertion by judge.',quotes=[])
    assert not review_question(NoQuote(),'How does Contrastive Token Editing work?',EVIDENCE)['supported']

def test_scanned_pdf_cannot_generate_a_question():
    doc=pymupdf.open();doc.new_page()
    with pytest.raises(ValueError,match='No extractable text'):
        extract_records('scan.pdf',doc.tobytes())

def test_missing_experiments_do_not_become_fabricated_results():
    text=Path('examples/quality/missing_experiments.md').read_text()
    evidence=[{'id':'missing-results','source':'synthetic.md','text':text}]
    _,state=engine(evidence=evidence)
    assert state['current_question']['quality_validation']['approved']
    assert not any(word in state['current_question']['text'] for word in ['accuracy','99.9','400','ImageNet'])

def test_pdf_column_blocks_are_not_spliced_into_disconnected_lines():
    doc=pymupdf.open();p=doc.new_page()
    p.insert_text((40,80),'We propose Contrastive Token Editing to reduce social bias.\nOur method updates selected model parameters.')
    p.insert_text((320,80),'We compare Gradient Ascent on held-out data.\nOur evaluation excludes multilingual prompts.',fontsize=8)
    records=extract_records('columns.pdf',doc.tobytes())
    assert any('Contrastive Token Editing' in r['text'] and 'Gradient Ascent' not in r['text'] for r in records)
    assert any('Gradient Ascent' in r['text'] and 'Contrastive Token Editing' not in r['text'] for r in records)

def test_legacy_history_is_preserved_for_faculty_without_student_prompt_leak(app_case):
    from test_voice import start,upload
    from backend.voice_models import VoiceTurn
    c,app,_,login=app_case;s=start(c);turn=upload(c,s)
    assert c.post(f'/api/voice/turns/{turn["id"]}/process').status_code==200
    with app.state.Session.begin() as db:
        t=db.get(VoiceTurn,turn['id']);q=copy.deepcopy(t.question);q.pop('quality_validation');q['text']='Project passage: broken lan-';t.question=q
    student=c.get(f'/api/voice/sessions/{s["id"]}/turns').json()
    assert student[0]['question']=='Earlier question retained for faculty review.'
    login('instructor')
    faculty=c.get(f'/api/voice/sessions/{s["id"]}/turns').json()
    assert faculty[0]['question']=='Project passage: broken lan-'
