import io,wave
from pathlib import Path
import pytest
from sqlalchemy import select
from backend.audio import WhisperSTT,SilentAudioError,NoSpeechDetectedError,decoded_signal,playable_wav
from backend.voice_models import VoiceTurn
from backend.db import Interview
from scripts.fixtures import tone
from test_voice import app_case,start,upload

def silent_wav():
    out=io.BytesIO()
    with wave.open(out,'wb') as w:w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000);w.writeframes(b'\0\0'*16000)
    return out.getvalue()

def test_local_whisper_rejects_silence_without_inventing_a_transcript():
    model=WhisperSTT.__new__(WhisperSTT)
    class NeverCalled:
        def transcribe(self,*a,**kw):raise AssertionError('Silent signal must not enter speech recognition')
    model.engine=NeverCalled()
    with pytest.raises(SilentAudioError):model.transcribe(silent_wav(),'audio/wav')

def test_finite_wav_decode_and_range_playback(app_case):
    c,app,_,_=app_case;s=start(c);turn=upload(c,s)
    full=c.get(f'/api/voice/turns/{turn["id"]}/audio?format=wav')
    assert full.status_code==200 and full.headers['content-type'].startswith('audio/wav')
    assert int(full.headers['content-length'])==len(full.content)
    with wave.open(io.BytesIO(full.content),'rb') as w:assert w.getnframes()/w.getframerate()==1
    partial=c.get(f'/api/voice/turns/{turn["id"]}/audio',headers={'Range':'bytes=0-43'})
    assert partial.status_code==206 and partial.content==full.content[:44]
    assert partial.headers['content-range'].startswith('bytes 0-43/')
    suffix=c.get(f'/api/voice/turns/{turn["id"]}/audio',headers={'Range':'bytes=-20'});assert suffix.content==full.content[-20:]
    assert c.get(f'/api/voice/turns/{turn["id"]}/audio',headers={'Range':'bytes=99999999-'}).status_code==416

def test_failed_audio_can_be_retaken_without_deleting_original(app_case):
    c,app,_,_=app_case;s=start(c);turn=upload(c,s,999)
    assert c.post(f'/api/voice/turns/{turn["id"]}/process').status_code==422
    with app.state.Session() as db:old_key=db.get(VoiceTurn,turn['id']).storage_key
    replacement={'question_id':s['current_question']['id'],'request_id':'retake-failed-answer','replace_failed':'true'}
    response=c.post(f'/api/voice/sessions/{s["id"]}/audio',data=replacement,files={'file':('retake.wav',tone(),'audio/wav')})
    assert response.status_code==201,response.text
    assert response.json()['id']==turn['id'] and response.json()['prior_recording_count']==1
    repeat=c.post(f'/api/voice/sessions/{s["id"]}/audio',data=replacement,files={'file':('retake.wav',tone(),'audio/wav')});assert repeat.json()['id']==turn['id']
    assert c.post(f'/api/voice/turns/{turn["id"]}/process').status_code==200
    assert c.get(f'/api/voice/turns/{turn["id"]}/audio?format=original&attempt=1').content==tone(999)
    assert app.state.voice_store.get(old_key)==tone(999)
    assert c.post(f'/api/voice/sessions/{s["id"]}/audio',data=replacement,files={'file':('a.wav',tone(1200),'audio/wav')}).status_code==409
    with app.state.Session() as db:assert len(db.get(Interview,s['id']).state['history'])==1

def test_silent_recording_has_actionable_error_and_retains_audio(app_case,monkeypatch):
    import backend.voice as voice
    c,app,_,_=app_case;s=start(c)
    class LocalSilentCheck:
        name='local-test';model='test'
        def transcribe(self,data,mime):
            if decoded_signal(data)[1]['digital_silence']:raise SilentAudioError('No microphone signal')
            raise AssertionError('Expected the silent fixture')
    monkeypatch.setattr(voice,'transcription_provider',lambda:LocalSilentCheck())
    r=c.post(f'/api/voice/sessions/{s["id"]}/audio',data={'question_id':s['current_question']['id'],'request_id':'silent-fixture-answer'},files={'file':('silent.wav',silent_wav(),'audio/wav')});assert r.status_code==201
    turn=r.json();r=c.post(f'/api/voice/turns/{turn["id"]}/process');assert r.status_code==422 and 'no microphone signal' in r.json()['detail']
    saved=c.get(f'/api/voice/sessions/{s["id"]}/turns').json()[0]
    assert saved['error_code']=='silent_audio_retained' and saved['can_replace_audio']
    assert saved['audio_diagnostics']['digital_silence']
    assert c.get(f'/api/voice/turns/{turn["id"]}/audio?format=original').content==silent_wav()
    with app.state.Session() as db:assert not db.get(Interview,s['id']).state['history']

def test_short_utterance_vad_retry_accepts_only_confident_speech():
    from types import SimpleNamespace
    model=WhisperSTT.__new__(WhisperSTT)
    class Engine:
        calls=[]
        def transcribe(self,*args,**kwargs):
            self.calls.append(kwargs)
            if kwargs['vad_filter']:return iter([]),None
            return iter([SimpleNamespace(text='This is my answer.',no_speech_prob=.05,avg_logprob=-.2,compression_ratio=1)]),None
    model.engine=Engine()
    assert model.transcribe(tone(),'audio/wav')=='This is my answer.'
    assert len(model.engine.calls)==2 and not model.engine.calls[1]['vad_filter']

def test_low_confidence_retry_does_not_invent_or_partially_submit_an_answer():
    from types import SimpleNamespace
    model=WhisperSTT.__new__(WhisperSTT)
    class Engine:
        def transcribe(self,*args,**kwargs):
            if kwargs['vad_filter']:return iter([]),None
            return iter([SimpleNamespace(text='Uncertain words',no_speech_prob=.64,avg_logprob=-.98,compression_ratio=1)]),None
    model.engine=Engine()
    with pytest.raises(NoSpeechDetectedError):model.transcribe(tone(),'audio/wav')

def test_unclear_speech_failure_message_is_distinct_from_silent_audio(app_case,monkeypatch):
    import backend.voice as voice
    c,app,_,_=app_case;s=start(c);t=upload(c,s)
    class UnclearSpeech:
        name='local';model='base.en'
        def transcribe(self,*args):raise NoSpeechDetectedError({'peak':.2,'rms':.05,'duration':1.62,'digital_silence':False,'speech_detected':False})
    monkeypatch.setattr(voice,'transcription_provider',lambda:UnclearSpeech())
    r=c.post(f'/api/voice/turns/{t["id"]}/process')
    assert r.status_code==422 and 'No clear speech' in r.json()['detail'] and '1.6-second' in r.json()['detail']
    saved=c.get(f'/api/voice/sessions/{s["id"]}/turns').json()[0]
    assert saved['error_code']=='no_clear_speech_audio_retained' and saved['can_replace_audio']
    assert saved['audio_diagnostics']['digital_silence'] is False
