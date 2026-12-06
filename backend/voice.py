import hashlib
import copy
import re
import hmac
import json
import logging
import os
import secrets
import threading
import time
import uuid
from collections import defaultdict
from fastapi import Depends, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, ConfigDict, field_validator
from sqlalchemy import select
from .db import AuthSession, User, Project, Interview
from .voice_models import Credential, Consent, VoiceTurn, AccessEvent
from .audio import PrivateLocalStore, transcription_provider, inspect_audio, decoded_signal, playable_wav, SilentAudioError, NoSpeechDetectedError

logger=logging.getLogger('align.voice')


def uid(): return str(uuid.uuid4())


def password_hash(value,salt=None):
    salt=salt or secrets.token_hex(16)
    return salt+':'+hashlib.scrypt(value.encode(),salt=bytes.fromhex(salt),n=16384,r=8,p=1).hex()


def seed_credentials(db):
    for name,password in [('student',os.getenv('STUDENT_PASSWORD','StudentDemo!2026')),('instructor',os.getenv('FACULTY_PASSWORD','FacultyDemo!2026'))]:
        if not db.get(Credential,name): db.add(Credential(user_id=name,password_hash=password_hash(password)))


class Login(BaseModel):
    username:str=Field(min_length=1,max_length=80)
    password:str=Field(min_length=1,max_length=200)

    @field_validator('username')
    @classmethod
    def normalize_username(cls,value):
        value=value.strip().lower()
        if not re.fullmatch(r'[a-z0-9][a-z0-9._-]{0,79}',value):
            raise ValueError('Enter your ASU ID using letters, numbers, dots, underscores or hyphens.')
        return value


class Register(Login):
    model_config=ConfigDict(extra='forbid')
    confirm_password:str=Field(min_length=1,max_length=200)


class ConsentBody(BaseModel):
    accepted:bool


class FlagBody(BaseModel):
    reason:str=Field(min_length=5,max_length=1500)


def install_voice(app,Session,authenticated,instructor,interview_access,project_access,controller,public_interview,mutation_lock):
    store=PrivateLocalStore(os.getenv('AUDIO_STORAGE_PATH','runtime/private-audio'))
    stt=None
    stt_lock=threading.Lock()
    attempts=defaultdict(list)

    def event(db,user,target,action):
        db.add(AccessEvent(id=uid(),actor_id=user.id,target_id=target,action=action,timestamp=time.time()))

    def throttle(request):
        address=request.client.host if request.client else 'local'
        attempts[address]=[t for t in attempts[address] if t>time.time()-300]
        if len(attempts[address])>=10: raise HTTPException(429,'Too many authentication attempts. Wait five minutes.')
        attempts[address].append(time.time())

    def open_session(db,user,response,action='login'):
        token=secrets.token_urlsafe(32)
        db.add(AuthSession(token_hash=hashlib.sha256(token.encode()).hexdigest(),user_id=user.id,expires_at=time.time()+7200))
        response.set_cookie('defense_session',token,httponly=True,samesite='strict',secure=os.getenv('COOKIE_SECURE','false')=='true',max_age=7200)
        event(db,user,user.id,action)
        return {'id':user.id,'name':user.name,'role':user.role}

    @app.middleware('http')
    async def session_cookie(request,call_next):
        if request.url.path.startswith(('/runtime','/data','/.env','/backend','/migrations')):
            return Response(status_code=404)
        if request.url.path.startswith('/api/'):
            if request.method not in {'GET','HEAD','OPTIONS'}:
                origin=request.headers.get('origin')
                if (origin and origin!=str(request.base_url).rstrip('/')) or request.headers.get('x-requested-with')!='defense-studio':
                    return Response(json.dumps({'detail':'Same-origin request header required.'}),status_code=403,media_type='application/json')
            cookie=request.cookies.get('defense_session')
            if cookie and not request.headers.get('authorization'):
                request.scope['headers']=[*request.scope['headers'],(b'authorization',('Bearer '+cookie).encode())]
        response=await call_next(request)
        response.headers['Cache-Control']='no-store'
        response.headers['X-Content-Type-Options']='nosniff'
        response.headers['Referrer-Policy']='no-referrer'
        response.headers['Permissions-Policy']='microphone=(self)'
        return response

    @app.post('/api/auth/login')
    def login(body:Login,request:Request,response:Response):
        throttle(request)
        with Session.begin() as db:
            cred=db.get(Credential,body.username)
            stored=cred.password_hash if cred else password_hash('invalid')
            if not cred or not hmac.compare_digest(stored,password_hash(body.password,stored.split(':')[0])):
                raise HTTPException(401,'Incorrect username or password.')
            u=db.get(User,cred.user_id)
            return open_session(db,u,response)

    @app.post('/api/auth/register',status_code=201)
    def register(body:Register,request:Request,response:Response):
        throttle(request)
        if body.password!=body.confirm_password:
            raise HTTPException(422,'Passwords do not match.')
        with mutation_lock,Session.begin() as db:
            if db.get(User,body.username):
                raise HTTPException(409,'An account already exists for this ASU ID. Sign in with its password.')
            template=db.get(Project,'assigned-project')
            if not template: raise HTTPException(409,'The course assignment is not ready. Contact your instructor.')
            user=User(id=body.username,name=body.username,role='student')
            db.add(user);db.flush()
            db.add(Credential(user_id=user.id,password_hash=password_hash(body.password)))
            # Each new account gets its own submission and evidence index. Never share another student's artifacts.
            db.add(Project(id=uid(),title='My NLP project defense',course_id=template.course_id,
                student_id=user.id,rubric=copy.deepcopy(template.rubric),profile={}))
            return open_session(db,user,response,'student_registered')

    @app.post('/api/voice/logout')
    def logout(response:Response,request:Request,user=Depends(authenticated)):
        token=request.cookies.get('defense_session','')
        with Session.begin() as db:
            row=db.get(AuthSession,hashlib.sha256(token.encode()).hexdigest())
            if row: db.delete(row)
        response.delete_cookie('defense_session')
        return {'ok':True}

    @app.get('/api/voice/config')
    def config(user=Depends(authenticated)):
        return {'synthetic_only':True,'stt':os.getenv('STT_PROVIDER','synthetic'),'tts':os.getenv('TTS_PROVIDER','browser'),'retention_days':int(os.getenv('AUDIO_RETENTION_DAYS','30'))}

    @app.post('/api/voice/consent')
    def consent(body:ConsentBody,user=Depends(authenticated)):
        if not body.accepted: raise HTTPException(422,'Recording authorization is required.')
        with Session.begin() as db:
            if not db.get(Consent,user.id): db.add(Consent(user_id=user.id,granted_at=time.time(),notice_version='synthetic-voice-v1'))
            event(db,user,user.id,'synthetic_recording_consent')
        return {'accepted':True}

    def serialize(t,user):
        diagnostics=t.result.get('audio_diagnostics')
        if diagnostics is None and t.status=='transcription_failed':
            try:_,diagnostics=decoded_signal(store.get(t.storage_key))
            except Exception:pass
        approved=t.question.get('quality_validation',{}).get('approved',False)
        visible_question=t.question['text'] if approved or user.role=='instructor' else 'Earlier question retained for faculty review.'
        result={'id':t.id,'session_id':t.session_id,'question_id':t.question_id,'question':visible_question,
            'duration':t.duration,'mime_type':t.mime_type,'status':t.status,'transcript':t.transcript,
            'stt_provider':t.stt_provider,'stt_model':t.stt_model,'submitted_at':t.submitted_at,'error_code':t.error_code,
            'transcribed_at':t.result.get('transcribed_at'),'evaluated_at':t.result.get('evaluated_at'),
            'audio_diagnostics':diagnostics,
            'can_replace_audio':t.status=='transcription_failed' and not t.transcript,
            'prior_recording_count':len(t.result.get('prior_recordings',[])),
            'playback':t.playback,'review_flags':t.review_flags}
        if user.role=='instructor': result.update(result=t.result,question_context=t.question,student_id=t.student_id,project_id=t.project_id)
        return result

    @app.get('/api/voice/sessions/{sid}/turns')
    def turns(sid:str,user=Depends(authenticated)):
        with Session.begin() as db:
            interview_access(db,sid,user)
            event(db,user,sid,'view_voice_transcript')
            return [serialize(t,user) for t in db.scalars(select(VoiceTurn).where(VoiceTurn.session_id==sid).order_by(VoiceTurn.submitted_at))]

    @app.post('/api/voice/sessions/{sid}/audio',status_code=201)
    async def upload(sid:str,question_id:str=Form(...),request_id:str=Form(...),playback:str=Form('{}'),replace_failed:bool=Form(False),
            file:UploadFile=File(...),user=Depends(authenticated)):
        if user.role!='student': raise HTTPException(403,'Student access required.')
        if not 8<=len(request_id)<=100: raise HTTPException(422,'Invalid request identifier.')
        with Session() as db:
            row=interview_access(db,sid,user)
            if not db.get(Consent,user.id): raise HTTPException(403,'Accept the recording notice first.')
        data=await file.read(20*1024*1024+1)
        try:
            from starlette.concurrency import run_in_threadpool
            duration,mime=await run_in_threadpool(inspect_audio,data,file.content_type or '')
            playback_data=json.loads(playback)
            if not isinstance(playback_data,dict): raise ValueError()
            # Store only known metadata, never arbitrary untrusted payloads.
            playback_data={k:playback_data[k] for k in ['provider','played_at','muted','speech_completed'] if k in playback_data}
        except Exception as exc: raise HTTPException(422,'Invalid audio, duration or playback metadata.') from exc
        digest=hashlib.sha256(data).hexdigest()
        with mutation_lock,Session.begin() as db:
            row=interview_access(db,sid,user)
            existing=db.scalar(select(VoiceTurn).where(VoiceTurn.student_id==user.id,VoiceTurn.request_id==request_id))
            if existing:
                if existing.session_id!=sid or existing.question_id!=question_id or existing.sha256!=digest: raise HTTPException(409,'Request identifier conflicts with a saved answer.')
                return serialize(existing,user)
            if row.status!='active' or row.state['current_question']['id']!=question_id: raise HTTPException(409,'Question is no longer active.')
            previous=db.scalar(select(VoiceTurn).where(VoiceTurn.session_id==sid,VoiceTurn.question_id==question_id))
            if previous:
                if previous.result.get('replacement_request_id')==request_id:
                    if previous.sha256!=digest:raise HTTPException(409,'Request identifier conflicts with a saved retake.')
                    return serialize(previous,user)
                if any(old.get('request_id')==request_id for old in previous.result.get('prior_recordings',[])):
                    raise HTTPException(409,'This request identifier belongs to an earlier recording attempt.')
                if not replace_failed or previous.status!='transcription_failed' or previous.transcript:
                    raise HTTPException(409,'Audio already saved. Retry it, or explicitly retake a failed transcription.')
                key=uid();store.put(key,data)
                try:
                    prior={'storage_key':previous.storage_key,'sha256':previous.sha256,'mime_type':previous.mime_type,
                        'duration':previous.duration,'submitted_at':previous.submitted_at,'error_code':previous.error_code,
                        'request_id':previous.result.get('replacement_request_id',previous.request_id),
                        'stt_provider':previous.stt_provider,'stt_model':previous.stt_model,
                        'audio_diagnostics':previous.result.get('audio_diagnostics')}
                    previous.result={**previous.result,'prior_recordings':previous.result.get('prior_recordings',[])+[prior],
                        'replacement_request_id':request_id,'audio_diagnostics':None}
                    previous.storage_key=key;previous.sha256=digest;previous.duration=duration;previous.mime_type=mime
                    previous.submitted_at=time.time();previous.status='uploaded';previous.error_code='';previous.playback=playback_data
                    event(db,user,previous.id,'failed_audio_retaken');db.flush();db.commit()
                    return serialize(previous,user)
                except Exception:store.delete(key);raise
            key=uid()
            turn=VoiceTurn(id=uid(),session_id=sid,project_id=row.project_id,student_id=user.id,question_id=question_id,
                request_id=request_id,question={**row.state['current_question'],'generated_at':row.state.get('question_generated_at',row.state['started_at'])},
                storage_key=key,sha256=digest,duration=duration,mime_type=mime,submitted_at=time.time(),status='uploaded',playback=playback_data,result={},review_flags=[])
            store.put(key,data)
            try:
                db.add(turn); db.flush(); event(db,user,turn.id,'audio_uploaded'); db.commit()
            except Exception:
                store.delete(key); raise
            return serialize(turn,user)

    @app.post('/api/voice/turns/{turn_id}/process')
    def process(turn_id:str,user=Depends(authenticated)):
        nonlocal stt
        # One worker and one lock: safe retry after interruption; no in-memory background jobs.
        with mutation_lock:
            with Session() as db:
                turn=db.get(VoiceTurn,turn_id)
                if not turn: raise HTTPException(404,'Audio turn not found.')
                interview_access(db,turn.session_id,user)
                if user.id!=turn.student_id: raise HTTPException(403,'Only the student may process this answer.')
                if turn.status=='deleted': raise HTTPException(410,'Recording deleted.')
                if turn.status=='completed': return serialize(turn,user)
                if db.get(Interview,turn.session_id).status!='active':
                    raise HTTPException(409,'This session is paused for faculty review. Saved audio is retained.')
                data=store.get(turn.storage_key)
                transcript=turn.transcript
            if not transcript:
                with Session.begin() as db:
                    turn=db.get(VoiceTurn,turn_id); turn.status='transcribing'; turn.error_code=''
                    turn.stt_provider=os.getenv('STT_PROVIDER','synthetic');turn.stt_model=os.getenv('WHISPER_MODEL','base.en') if turn.stt_provider=='whisper' else 'pcm-tone-fixture-v1'
                try:
                    stage='initialization'
                    with stt_lock:
                        stt=stt or transcription_provider()
                        stage='transcription'
                        transcript=stt.transcribe(data,turn.mime_type)
                    if not transcript.strip(): raise ValueError('Empty transcript')
                    import importlib.metadata
                    version=importlib.metadata.version('faster-whisper') if stt.name=='faster-whisper-local' else '1'
                    with Session.begin() as db:
                        turn=db.get(VoiceTurn,turn_id); turn.transcript=transcript; turn.stt_provider=stt.name; turn.stt_model=stt.model+' / '+version; turn.status='transcribed'
                        turn.result={**turn.result,'transcribed_at':time.time()}
                except Exception as exc:
                    silence=isinstance(exc,SilentAudioError)
                    unclear=isinstance(exc,NoSpeechDetectedError)
                    logger.exception('Local transcription failed: turn=%s stage=%s',turn_id,stage)
                    with Session.begin() as db:
                        turn=db.get(VoiceTurn,turn_id);turn.status='transcription_failed'
                        turn.error_code='silent_audio_retained' if silence else 'no_clear_speech_audio_retained' if unclear else 'stt_initialization_failed_audio_retained' if stage=='initialization' else 'transcription_failed_audio_retained'
                        turn.result={**turn.result,'transcription_failure':{'stage':stage,'exception_type':type(exc).__name__,'at':time.time()}}
                        if silence:turn.result={**turn.result,'audio_diagnostics':{'digital_silence':True,'peak':0.0}}
                        if unclear:turn.result={**turn.result,'audio_diagnostics':exc.signal}
                        event(db,user,turn.id,'silent_audio_detected' if silence else 'transcription_failed')
                    message=('Your recording contains no microphone signal. It is saved, but there is no speech to transcribe. Check the input meter, select the correct microphone, and retake this answer.' if silence else
                        f'No clear speech was detected in this {exc.signal["duration"]:.1f}-second recording. Your audio is retained. Play it back, then retake with a complete spoken answer.' if unclear else
                        'Local speech recognition could not start. Your audio is saved. Check the server traceback and the cached Whisper model, then retry saved audio processing.' if stage=='initialization' else
                        'Transcription failed. Audio is retained. Retry saved audio processing or flag it for faculty review.')
                    raise HTTPException(422,message)
            with Session.begin() as db:
                turn=db.get(VoiceTurn,turn_id); turn.status='evaluating'; turn.error_code=''
            try:
                with Session.begin() as db:
                    turn=db.get(VoiceTurn,turn_id)
                    row=interview_access(db,turn.session_id,user)
                    if row.state['current_question']['id']!=turn.question_id: raise ValueError('Question changed')
                    state=controller.answer(row.state,turn.transcript,turn.request_id)
                    state['question_generated_at']=time.time()
                    row.state=state; row.status=state['status']
                    last=state['history'][-1]
                    turn.result={**turn.result,'evaluated_at':time.time(),'evaluation':last['evaluation'],'follow_up_decision':last['next_action'],'next_question_id':state['current_question']['id'] if row.status=='active' else None,'competency_id':turn.question['competency']}
                    turn.status='completed'; turn.error_code=''; event(db,user,turn.id,'transcript_evaluated')
                    db.flush()
                    return serialize(turn,user)
            except Exception:
                with Session.begin() as db:
                    turn=db.get(VoiceTurn,turn_id); turn.status='evaluation_failed'; turn.error_code='evaluation_failed_transcript_retained'
                raise HTTPException(502,'Evaluation failed. Saved audio and original transcript are retained; retry safely.')

    @app.get('/api/voice/turns/{turn_id}/audio')
    def audio(turn_id:str,request:Request,format:str='wav',attempt:int=0,user=Depends(authenticated)):
        with Session.begin() as db:
            t=db.get(VoiceTurn,turn_id)
            if not t: raise HTTPException(404,'Audio turn not found.')
            interview_access(db,t.session_id,user)
            if t.status=='deleted': raise HTTPException(410,'Recording deleted.')
            event(db,user,t.id,'audio_accessed')
            if format not in {'wav','original'} or attempt<0:raise HTTPException(422,'Invalid audio format or attempt.')
            prior=t.result.get('prior_recordings',[])
            if attempt>len(prior):raise HTTPException(404,'Recording attempt not found.')
            selected=prior[attempt-1] if attempt else {'storage_key':t.storage_key,'mime_type':t.mime_type}
            data=store.get(selected['storage_key'])
            if format=='wav':data=playable_wav(data)
            mime='audio/wav' if format=='wav' else selected['mime_type']
            size=len(data);headers={'Content-Disposition':'inline; filename="answer.wav"' if format=='wav' else 'inline; filename="answer-original.audio"','Accept-Ranges':'bytes'}
            # Native browser players need finite length and byte ranges for duration/seeking.
            range_header=request.headers.get('range')
            if range_header:
                import re
                match=re.fullmatch(r'bytes=(\d*)-(\d*)',range_header)
                if len(range_header)>120 or not match or not any(match.groups()):return Response(status_code=416,headers={'Content-Range':f'bytes */{size}'})
                left,right=match.groups()
                begin=int(left) if left else max(0,size-int(right));end=min(size-1,int(right)) if left and right else size-1
                if begin>=size or begin>end:return Response(status_code=416,headers={'Content-Range':f'bytes */{size}'})
                headers['Content-Range']=f'bytes {begin}-{end}/{size}'
                return Response(data[begin:end+1],status_code=206,media_type=mime,headers=headers)
            return Response(data,media_type=mime,headers=headers)

    @app.post('/api/voice/turns/{turn_id}/flag')
    def flag(turn_id:str,body:FlagBody,user=Depends(authenticated)):
        with mutation_lock,Session.begin() as db:
            t=db.get(VoiceTurn,turn_id)
            if not t: raise HTTPException(404,'Turn not found.')
            interview_access(db,t.session_id,user)
            t.review_flags=t.review_flags+[{'by':user.id,'role':user.role,'reason':body.reason,'at':time.time()}]
            event(db,user,t.id,'review_flagged')
            return serialize(t,user)

    @app.delete('/api/voice/turns/{turn_id}/audio')
    def delete_audio(turn_id:str,user=Depends(authenticated)):
        with mutation_lock,Session.begin() as db:
            t=db.get(VoiceTurn,turn_id)
            if not t: raise HTTPException(404,'Turn not found.')
            interview_access(db,t.session_id,user)
            store.delete(t.storage_key); t.status='deleted'; event(db,user,t.id,'audio_deleted')
            for prior in t.result.get('prior_recordings',[]):store.delete(prior['storage_key'])
        return {'deleted':True,'note':'Transcript and assessment history retained for review; no research export is enabled.'}

    app.state.voice_store=store
