import copy
import time
import pytest

from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.db import Artifact, Chunk, Interview
from backend.main import create_app
from backend.voice_models import VoiceTurn
from test_voice import H, app_case, start, upload


def report(client, name, method):
    text=(f'We propose {method} to reduce bias in language models. '
          f'We compare {method} against a shared baseline on held-out data.\n\n'
          'We measure accuracy on 100 evaluation prompts. Accuracy increases from 0.60 to 0.80.\n\n'
          'Our evaluation excludes multilingual prompts. This limitation prevents conclusions about multilingual generalization.')
    response=client.post('/api/projects/assigned-project/artifacts',files={'file':(name,text.encode(),'text/markdown')})
    assert response.status_code==201,response.text
    return response.json()['id']


def answer(client, session, number):
    turn=upload(client,session,2400,f'six-question-answer-{session["id"]}-{number}')
    response=client.post(f'/api/voice/turns/{turn["id"]}/process')
    assert response.status_code==200,response.text
    return client.get(f'/api/interviews/{session["id"]}').json()


def test_selected_report_only_six_answers_and_resume_after_restart(app_case):
    client,app,url,_=app_case
    old=report(client,'old.md','CTAB-GAN')
    selected=report(client,'chosen.md','Vector Negation')
    # Multiple reports require an explicit choice, never a silent old-file fallback.
    assert client.post('/api/projects/assigned-project/interviews').status_code==422
    session=client.post(f'/api/projects/assigned-project/interviews?artifact_id={selected}').json()
    sid=session['id']
    for number in range(2):
        assert session['status']=='active' and 'CTAB-GAN' not in session['current_question']['text']
        session=answer(client,session,number)
    with app.state.Session.begin() as db:
        row=db.get(Interview,sid);state=copy.deepcopy(row.state)
        state['started_at']=time.time()-86400;state['remaining_time']=0;row.state=state
    # Closing the browser/server must not consume unanswered questions or complete the attempt.
    restarted_app=create_app(url)
    with TestClient(restarted_app,headers=H,cookies=dict(client.cookies)) as restarted:
        response=restarted.post(f'/api/interviews/{sid}/resume')
        assert response.status_code==200,response.text
        resumed=response.json()
        assert resumed['id']==sid and resumed['answered']==2 and resumed['status']=='active'
        assert resumed['current_question']['id']==session['current_question']['id']
        for number in range(2,6):
            assert resumed['status']=='active'
            resumed=answer(restarted,resumed,number)
        assert resumed['status']=='completed' and resumed['answered']==6
        assert restarted.post(f'/api/interviews/{sid}/resume').status_code==409
        again=restarted.post(f'/api/projects/assigned-project/interviews?artifact_id={selected}').json()
        assert again['id']!=sid and again['status']=='active' and again['answered']==0
    with app.state.Session() as db:
        row=db.get(Interview,sid)
        assert row.state['artifact_id']==selected and row.state['termination_reason']=='question_limit'
        allowed={c.id for c in db.scalars(select(Chunk).where(Chunk.artifact_id==selected))}
        for turn in row.state['history']:
            assert 'CTAB-GAN' not in turn['question']['text']
            assert set(turn['question']['source_ids'])<=allowed
            assert all(e['id'] in allowed for e in turn['question']['retrieval_context'])
        assert len(list(db.scalars(select(VoiceTurn).where(VoiceTurn.session_id==sid))))==6
        assert db.get(Artifact,old)


@pytest.mark.parametrize('sufficient',[True,False])
def test_old_premature_completion_becomes_resumable_without_losing_answers(app_case,sufficient):
    client,app,_,_=app_case
    session=start(client)
    session=answer(client,session,0);session=answer(client,session,1)
    with app.state.Session.begin() as db:
        row=db.get(Interview,session['id']);saved=copy.deepcopy(row.state)
        saved.update(status='completed',termination_reason='deadline',feedback={'old':'preserved'},
                     current_question=saved['history'][-1]['question'])
        # Persisted states omit the transient answer field. Legacy timeouts may
        # still need a follow-up on an insufficient final answer after resuming.
        saved.pop('answer',None)
        saved['evaluation']['sufficient']=sufficient
        saved['history'][-1]['evaluation']['sufficient']=sufficient
        saved['follow_up_count']=0
        saved.pop('artifact_id',None);saved.pop('project_profile',None)
        row.status='completed';row.state=saved
    visible=client.get(f'/api/interviews/{session["id"]}').json()
    assert visible['status']=='incomplete' and visible['can_resume']
    record=next(r for r in client.get('/api/interviews').json() if r['id']==session['id'])
    assert record['status']=='incomplete' and record['turns']==2
    resumed=client.post(f'/api/interviews/{session["id"]}/resume')
    assert resumed.status_code==200,resumed.text
    assert resumed.json()['status']=='active' and resumed.json()['answered']==2
    with app.state.Session() as db:
        state=db.get(Interview,session['id']).state
        assert len(state['history'])==2 and state['previous_completions'][0]['feedback']=={'old':'preserved'}
        assert state['artifact_id'] and 'feedback' not in state


def test_same_report_can_be_selected_again_without_duplicating_index(app_case):
    client,app,_,_=app_case
    first=report(client,'chosen.md','Vector Negation')
    assert report(client,'chosen.md','Vector Negation')==first
    with app.state.Session() as db:
        assert len(list(db.scalars(select(Artifact))))==1


def test_new_assessment_model_start_failure_is_diagnosed_and_retryable(app_case,monkeypatch):
    import backend.voice as voice
    from backend.audio import SyntheticSTT
    client,app,_,_=app_case;session=start(client);turn=upload(client,session)
    def unavailable():raise RuntimeError('Model fixture unavailable')
    monkeypatch.setattr(voice,'transcription_provider',unavailable)
    response=client.post(f'/api/voice/turns/{turn["id"]}/process')
    assert response.status_code==422 and 'could not start' in response.json()['detail']
    with app.state.Session() as db:
        saved=db.get(VoiceTurn,turn['id'])
        assert saved.error_code=='stt_initialization_failed_audio_retained'
        assert saved.result['transcription_failure']['stage']=='initialization'
        assert app.state.voice_store.get(saved.storage_key)
        assert db.get(Interview,session['id']).status=='active'
    monkeypatch.setattr(voice,'transcription_provider',SyntheticSTT)
    assert client.post(f'/api/voice/turns/{turn["id"]}/process').status_code==200
    assert client.get(f'/api/interviews/{session["id"]}').json()['answered']==1
