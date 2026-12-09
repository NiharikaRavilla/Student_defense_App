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
from functools import lru_cache
from collections import defaultdict
from fastapi import Depends, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, ConfigDict, field_validator
from sqlalchemy import select
from jwt import PyJWKClient, decode as jwt_decode
from .db import AuthSession, User, Project, Interview, Artifact
from .voice_models import Credential, Consent, VoiceTurn, AccessEvent
from .audio import PrivateLocalStore, transcription_provider, inspect_audio, decoded_signal, playable_wav, SilentAudioError, NoSpeechDetectedError
from .file_records import upsert_conversation_turn, migrate_conversation_user_id
from .identity_migration import rekey_cognito_user

logger=logging.getLogger('align.voice')

@lru_cache(maxsize=4)
def cognito_jwks(issuer):
    return PyJWKClient(f'{issuer}/.well-known/jwks.json',cache_keys=True)


def uid(): return str(uuid.uuid4())


def password_hash(value,salt=None):
    salt=salt or secrets.token_hex(16)
    return salt+':'+hashlib.scrypt(value.encode(),salt=bytes.fromhex(salt),n=16384,r=8,p=1).hex()


def seed_credentials(db):
    for name,password in [('student',os.getenv('STUDENT_PASSWORD','StudentDemo!2026'))]:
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


class LocalStudentStart(BaseModel):
    model_config=ConfigDict(extra='forbid')
    student_id:str=Field(min_length=1,max_length=80)
    email:str=Field(min_length=3,max_length=254)
    accepted:bool

    @field_validator('student_id')
    @classmethod
    def normalize_student_id(cls,value):
        value=value.strip().lower()
        if not re.fullmatch(r'[a-z0-9][a-z0-9._-]{0,79}',value):
            raise ValueError('Enter a student ID using letters, numbers, dots, underscores or hyphens.')
        return value

    @field_validator('email')
    @classmethod
    def normalize_email(cls,value):
        value=value.strip().lower()
        if len(value)>254 or not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+',value):
            raise ValueError('Enter a valid email address.')
        return value


class ConsentBody(BaseModel):
    accepted:bool
    student_id:str|None=None

    @field_validator('student_id')
    @classmethod
    def normalize_student_id(cls,value):
        if value is None:return value
        value=value.strip().lower()
        if not re.fullmatch(r'[a-z0-9][a-z0-9._-]{0,79}',value):
            raise ValueError('Enter a student ID using letters, numbers, dots, underscores or hyphens.')
        return value


def install_voice(app,Session,authenticated,interview_access,project_access,controller,public_interview,mutation_lock):
    store=PrivateLocalStore(os.getenv('AUDIO_STORAGE_PATH','runtime/private-audio'))
    stt=None
    stt_lock=threading.Lock()
    attempts=defaultdict(list)

    def mirror_completed_turn(turn_id, user):
        """Mirror a successfully evaluated answer after its database commit."""
        with Session() as db:
            turn=db.get(VoiceTurn,turn_id)
            if not turn or turn.status!='completed':
                return
            row=db.get(Interview,turn.session_id)
            if not row or row.student_id!=user.id:
                raise ValueError('Completed turn has no matching student interview')
            artifact=db.get(Artifact,row.state.get('artifact_id'))
            if not artifact:
                raise ValueError('Interview artifact is missing')
            history=next((item for item in row.state.get('history',[])
                          if item.get('question',{}).get('id')==turn.question_id),None)
            if not history:
                raise ValueError('Completed turn is missing from interview history')
            answered_at=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime(turn.result.get('evaluated_at',turn.submitted_at)))
            record={
                'schema_version':1,
                'user_id':turn.student_id,
                'project_id':turn.project_id,
                'document_id':artifact.digest,
                'interviews_id':row.id,
                'question_id':turn.question_id,
                'question':history['question']['text'],
                'answer':history['answer'],
                'evaluation':history.get('evaluation',{}),
                'answered_at':answered_at,
                'turn_id':turn.id,
            }
        upsert_conversation_turn(record)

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
        if os.getenv('AUTH_MODE','password')!='password': raise HTTPException(404,'Password sign-in is not enabled for this deployment.')
        throttle(request)
        with Session.begin() as db:
            cred=db.get(Credential,body.username)
            stored=cred.password_hash if cred else password_hash('invalid')
            if not cred or not hmac.compare_digest(stored,password_hash(body.password,stored.split(':')[0])):
                raise HTTPException(401,'Incorrect username or password.')
            u=db.get(User,cred.user_id)
            if not u or u.role!='student': raise HTTPException(403,'Student sign-in only.')
            return open_session(db,u,response)

    @app.post('/api/auth/register',status_code=201)
    def register(body:Register,request:Request,response:Response):
        if os.getenv('AUTH_MODE','password')!='password': raise HTTPException(404,'Password registration is not enabled for this deployment.')
        throttle(request)
        if body.password!=body.confirm_password:
            raise HTTPException(422,'Passwords do not match.')
        with mutation_lock,Session.begin() as db:
            if db.get(User,body.username):
                raise HTTPException(409,'An account already exists for this ASU ID. Sign in with its password.')
            template=db.get(Project,'assigned-project')
            if not template: raise HTTPException(409,'The local student workspace is not ready. Restart the local app and try again.')
            user=User(id=body.username,name=body.username,role='student')
            db.add(user);db.flush()
            db.add(Credential(user_id=user.id,password_hash=password_hash(body.password)))
            # Each new account gets its own submission and evidence index. Never share another student's artifacts.
            db.add(Project(id=uid(),title='My NLP project defense',course_id=template.course_id,
                student_id=user.id,rubric=[],profile={}))
            return open_session(db,user,response,'student_registered')

    @app.post('/api/auth/local-session',status_code=200)
    def local_student_session(body:LocalStudentStart,request:Request,response:Response):
        if os.getenv('AUTH_MODE','password')!='local_identity': raise HTTPException(404,'Local identity entry is not enabled for this deployment.')
        if not body.accepted: raise HTTPException(422,'Accept the consent notice to continue.')
        throttle(request)
        with mutation_lock,Session.begin() as db:
            template=db.get(Project,'assigned-project')
            if not template: raise HTTPException(409,'The local demo assignment is not ready.')
            user=db.get(User,body.student_id)
            email_owner=db.scalar(select(User).where(User.email==body.email))
            if email_owner and email_owner.id!=body.student_id:
                raise HTTPException(409,'That email is already associated with a different student ID.')
            if user and user.role!='student':
                raise HTTPException(409,'That student ID cannot be used for a student session.')
            if user and user.email and user.email!=body.email:
                raise HTTPException(409,'That student ID is already associated with a different email.')
            if not user:
                user=User(id=body.student_id,name=body.student_id,role='student',email=body.email)
                db.add(user);db.flush()
            elif not user.email:
                user.email=body.email
            has_project=db.scalar(select(Project.id).where(Project.student_id==user.id).limit(1))
            if not has_project:
                db.add(Project(id=uid(),title='My NLP project defense',course_id=template.course_id,
                    student_id=user.id,rubric=[],profile={}))
            if not db.get(Consent,user.id):
                db.add(Consent(user_id=user.id,granted_at=time.time(),notice_version='local-demo-v2'))
            event(db,user,user.id,'local_student_consent')
            result=open_session(db,user,response,'local_student_session')
            return {**result,'email':user.email,'consented':True}

    class CognitoSession(BaseModel):
        model_config=ConfigDict(extra='forbid')
        id_token:str=Field(min_length=20,max_length=10000)
        student_id:str|None=Field(default=None,min_length=1,max_length=80)
        accepted:bool=False

        @field_validator('student_id')
        @classmethod
        def normalize_student_id(cls,value):
            if value is None:return value
            value=value.strip().lower()
            if not re.fullmatch(r'[a-z0-9][a-z0-9._-]{0,79}',value):
                raise ValueError('Enter a student ID using letters, numbers, dots, underscores or hyphens.')
            return value

    @app.post('/api/auth/cognito-session')
    def cognito_session(body:CognitoSession,request:Request,response:Response):
        if os.getenv('AUTH_MODE')!='cognito': raise HTTPException(404,'Cognito sign-in is not enabled for this deployment.')
        region=os.getenv('COGNITO_REGION','')
        pool_id=os.getenv('COGNITO_USER_POOL_ID','')
        client_id=os.getenv('COGNITO_CLIENT_ID','')
        if not region or not pool_id or not client_id:
            raise HTTPException(503,'Cognito is not fully configured on this server.')
        issuer=f'https://cognito-idp.{region}.amazonaws.com/{pool_id}'
        try:
            key=cognito_jwks(issuer).get_signing_key_from_jwt(body.id_token).key
            claims=jwt_decode(body.id_token,key,algorithms=['RS256'],issuer=issuer,audience=client_id)
        except Exception as exc:
            logger.info('Rejected Cognito token: %s',type(exc).__name__)
            raise HTTPException(401,'Cognito sign-in could not be verified. Please sign in again.') from exc
        if claims.get('token_use')!='id':
            raise HTTPException(401,'Cognito token is not valid for this app client.')
        subject=claims.get('sub','')
        email=claims.get('email','').strip().lower()
        if not subject or not email or claims.get('email_verified') not in (True,'true'):
            raise HTTPException(403,'A verified email address is required to continue.')
        throttle(request)
        if not body.student_id:
            # Verify the Cognito identity first, then collect the student ID on consent.
            # New user rows are deferred until both values are available.
            with mutation_lock,Session.begin() as db:
                user=db.scalar(select(User).where(User.cognito_sub==subject))
                if user:
                    if user.role!='student':
                        raise HTTPException(403,'This account cannot access the student app.')
                    email_owner=db.scalar(select(User).where(User.email==email))
                    if email_owner and email_owner.id!=user.id:
                        raise HTTPException(409,'This email is already linked to another app account. Contact the app administrator.')
                    user.email=email
                    consented=db.get(Consent,user.id) is not None
                    if consented:
                        template=db.get(Project,'assigned-project')
                        if template and not db.scalar(select(Project.id).where(Project.student_id==user.id).limit(1)):
                            db.add(Project(id=uid(),title='My project defense',course_id=template.course_id,
                                student_id=user.id,rubric=[],profile={}))
                        result=open_session(db,user,response,'cognito_sign_in')
                        result.update({'email':user.email,'consented':True})
                        return result
            return {'email':email,'needs_consent':True}
        if not body.accepted:
            raise HTTPException(422,'Accept the consent notice to continue.')
        moved_from=None
        with mutation_lock,Session.begin() as db:
            template=db.get(Project,'assigned-project')
            if not template: raise HTTPException(409,'The student workspace is not ready. Restart the app and try again.')
            user=db.scalar(select(User).where(User.cognito_sub==subject))
            email_owner=db.scalar(select(User).where(User.email==email))
            if email_owner and (not user or email_owner.id!=user.id):
                raise HTTPException(409,'This email is already linked to another app account. Contact the app administrator.')
            if not user:
                if db.get(User,body.student_id):
                    raise HTTPException(409,'That student ID is already linked to another app account.')
                user=User(id=body.student_id,name=body.student_id,role='student',email=email,cognito_sub=subject)
                db.add(user);db.flush()
            elif user.role!='student':
                raise HTTPException(403,'This account cannot access the student app.')
            else:
                if user.id!=body.student_id:
                    if db.get(Consent,user.id):
                        raise HTTPException(409,'That student ID does not match this Cognito account.')
                    try:
                        moved_from=user.id
                        user=rekey_cognito_user(db,user,body.student_id)
                    except ValueError as exc:
                        raise HTTPException(409,str(exc)) from exc
                user.email=email
                user.name=body.student_id
            if not db.scalar(select(Project.id).where(Project.student_id==user.id).limit(1)):
                db.add(Project(id=uid(),title='My project defense',course_id=template.course_id,
                    student_id=user.id,rubric=[],profile={}))
            if not db.get(Consent,user.id):
                db.add(Consent(user_id=user.id,granted_at=time.time(),notice_version='synthetic-voice-v1'))
            event(db,user,user.id,'synthetic_voice_consent')
            result=open_session(db,user,response,'cognito_sign_in')
            result.update({'email':user.email,'consented':True})
        if moved_from:
            migrate_conversation_user_id(moved_from,body.student_id)
        return result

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
        if os.getenv('AUTH_MODE')=='cognito' and not body.student_id:
            raise HTTPException(422,'Enter your student ID to continue.')
        moved_from=None
        with Session.begin() as db:
            stored_user=db.get(User,user.id)
            if body.student_id:
                if os.getenv('AUTH_MODE')=='cognito' and stored_user.cognito_sub:
                    if stored_user.id!=body.student_id:
                        if db.get(Consent,stored_user.id):
                            raise HTTPException(409,'That student ID does not match this Cognito account.')
                        moved_from=stored_user.id
                        try:
                            stored_user=rekey_cognito_user(db,stored_user,body.student_id)
                        except ValueError as exc:
                            raise HTTPException(409,str(exc)) from exc
                    stored_user.name=body.student_id
                elif stored_user.id==body.student_id:
                    stored_user.name=body.student_id
            if not db.get(Consent,stored_user.id):
                db.add(Consent(user_id=stored_user.id,granted_at=time.time(),notice_version='synthetic-voice-v1'))
            event(db,stored_user,stored_user.id,'synthetic_voice_consent')
            response={'accepted':True,'id':stored_user.id,'name':stored_user.name,'email':stored_user.email}
        if moved_from:
            migrate_conversation_user_id(moved_from,response['id'])
        return response

    def serialize(t,user):
        diagnostics=t.result.get('audio_diagnostics')
        if diagnostics is None and t.status=='transcription_failed':
            try:_,diagnostics=decoded_signal(store.get(t.storage_key))
            except Exception:pass
        visible_question=t.question['text'] if t.question.get('quality_validation',{}).get('approved') else 'Paper-based question unavailable; retry question preparation.'
        result={'id':t.id,'session_id':t.session_id,'question_id':t.question_id,'question':visible_question,
            'duration':t.duration,'mime_type':t.mime_type,'status':t.status,'transcript':t.transcript,
            'stt_provider':t.stt_provider,'stt_model':t.stt_model,'submitted_at':t.submitted_at,'error_code':t.error_code,
            'transcribed_at':t.result.get('transcribed_at'),'evaluated_at':t.result.get('evaluated_at'),
            'audio_diagnostics':diagnostics,
            'can_replace_audio':t.status=='transcription_failed' and not t.transcript,
            'prior_recording_count':len(t.result.get('prior_recordings',[])),
            'playback':t.playback}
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
                storage_key=key,sha256=digest,duration=duration,mime_type=mime,submitted_at=time.time(),status='uploaded',playback=playback_data,result={})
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
                if turn.status=='completed':
                    response=serialize(turn,user)
                    mirror_completed_turn(turn_id,user)
                    return response
                if db.get(Interview,turn.session_id).status!='active':
                    raise HTTPException(409,'This session has no active question. Retry question preparation before recording.')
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
                        'Transcription failed. Audio is retained. Retry saved audio processing.')
                    raise HTTPException(422,message)
            with Session.begin() as db:
                turn=db.get(VoiceTurn,turn_id); turn.status='evaluating'; turn.error_code=''
            response=None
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
                    response=serialize(turn,user)
            except Exception:
                with Session.begin() as db:
                    turn=db.get(VoiceTurn,turn_id); turn.status='evaluation_failed'; turn.error_code='evaluation_failed_transcript_retained'
                raise HTTPException(502,'Evaluation failed. Saved audio and original transcript are retained; retry safely.')
            mirror_completed_turn(turn_id,user)
            return response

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

    @app.delete('/api/voice/turns/{turn_id}/audio')
    def delete_audio(turn_id:str,user=Depends(authenticated)):
        with mutation_lock,Session.begin() as db:
            t=db.get(VoiceTurn,turn_id)
            if not t: raise HTTPException(404,'Turn not found.')
            interview_access(db,t.session_id,user)
            store.delete(t.storage_key); t.status='deleted'; event(db,user,t.id,'audio_deleted')
            for prior in t.result.get('prior_recordings',[]):store.delete(prior['storage_key'])
        return {'deleted':True,'note':'Transcript and assessment history remain in this student workspace.'}

    app.state.voice_store=store
