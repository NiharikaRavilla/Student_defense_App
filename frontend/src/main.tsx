import React,{useEffect,useState} from 'react';
import {createRoot} from 'react-dom/client';
import {api,type Session,type Turn} from './api';
import {VoiceAnswer} from './VoiceAnswer';
import {CognitoSignInPage} from './CognitoSignInPage';
import {LocalConsentPage} from './LocalConsentPage';
import {CognitoConsentPage} from './CognitoConsentPage';
import {completeCognitoLogin,type CognitoConfig} from './cognito';
import './style.css';

type User={id:string;name:string;role:string;email?:string|null;consented?:boolean};
export function App(){
 const [user,setUser]=useState<User|null>(null),[authMode,setAuthMode]=useState('local_identity'),[cognitoConfig,setCognitoConfig]=useState<CognitoConfig|null>(null),[pendingCognito,setPendingCognito]=useState<{idToken:string;email:string}|null>(null),[loading,setLoading]=useState(true),[projects,setProjects]=useState<any[]>([]),[records,setRecords]=useState<any[]>([]),[project,setProject]=useState<any>(null),[session,setSession]=useState<Session|null>(null),[turns,setTurns]=useState<Turn[]>([]),[config,setConfig]=useState<any>({}),[consent,setConsent]=useState(false),[studentId,setStudentId]=useState(''),[accepted,setAccepted]=useState(false),[error,setError]=useState(''),[busy,setBusy]=useState(false),[notice,setNotice]=useState('');
 const [selectedReport,setSelectedReport]=useState<{projectId:string;name:string;artifactId?:string;status:'uploading'|'ready'|'failed'}|null>(null);
 async function refresh(){const [p,r,c]=await Promise.all([api<any[]>('/projects'),api<any[]>('/interviews'),api('/voice/config')]);setProjects(p);setRecords(r);setConfig(c)}
 async function loadSession(id:string){const [s,t]=await Promise.all([api<Session>(`/interviews/${id}`),api<Turn[]>(`/voice/sessions/${id}/turns`)]);setSession(s);setTurns(t);window.history.replaceState(null,'',`?session=${id}`)}
 async function resumeSession(id:string){await api(`/interviews/${id}/resume`,{method:'POST'});await loadSession(id);await refresh()}
 useEffect(()=>{if(session?.status!=='active')return;const warn=(event:BeforeUnloadEvent)=>{event.preventDefault();event.returnValue=''};window.addEventListener('beforeunload',warn);return()=>window.removeEventListener('beforeunload',warn)},[session?.status]);
 useEffect(()=>{let active=true;const boot=async()=>{
  let mode='local_identity',cognitoPending=false;
  let appConfig:{auth_mode:string;cognito?:CognitoConfig};
  try{appConfig=await api('/app-config');mode=appConfig.auth_mode;if(active){setAuthMode(mode);setCognitoConfig(appConfig.cognito||null)}}catch{appConfig={auth_mode:mode}}
  if(mode==='cognito'){
   const params=new URLSearchParams(location.search),code=params.get('code'),state=params.get('state'),oauthError=params.get('error_description')||params.get('error');
   if(oauthError){if(active)setError(oauthError);window.history.replaceState(null,'','/');}
   else if(code&&state&&appConfig.cognito){
    try{
     const idToken=await completeCognitoLogin(appConfig.cognito,code,state);
     const profile=await api<User&{needs_consent?:boolean}>('/auth/cognito-session',{method:'POST',body:JSON.stringify({id_token:idToken})});
     if(active&&profile.consented){setUser(profile);setAccepted(true);await refresh()}
     else if(active)setPendingCognito({idToken,email:profile.email||''});
     cognitoPending=true;window.history.replaceState(null,'','/')
    }
    catch(e){if(active)setError((e as Error).message);window.history.replaceState(null,'','/')}
   }
  }
  try{if(!cognitoPending){
   const u=await api<User>('/auth/me');if(!active)return;
   if(u.role!=='student'){await api('/voice/logout',{method:'POST'});return}
   if(mode==='local_identity'&&(!u.email||!u.consented)){await api('/voice/logout',{method:'POST'});return}
   setUser(u);setAccepted(Boolean(u.consented));await refresh();const id=new URLSearchParams(location.search).get('session');if(id)await loadSession(id)
  }}catch{}
  finally{if(active)setLoading(false)}
 };void boot();return()=>{active=false}},[]);
 async function task(fn:()=>Promise<void>){setBusy(true);setError('');setNotice('');try{await fn()}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
 async function authorize(){const result=await api<{accepted:boolean;id?:string;name?:string;email?:string}>('/voice/consent',{method:'POST',body:JSON.stringify({accepted:true,...(authMode==='cognito'?{student_id:studentId}:{})})});if(user&&result.id)setUser({...user,id:result.id,name:result.name||user.name,email:result.email||user.email});setAccepted(true)}
 if(loading)return <p className="loading">Opening your voice workspace…</p>;
 const onAuthenticated=async(u:User)=>{setPendingCognito(null);setUser(u);setSession(null);setProject(null);setAccepted(Boolean(u.consented));setConsent(false);window.history.replaceState(null,'','/');await refresh()};
 if(!user){if(authMode==='local_identity')return <LocalConsentPage onAuthenticated={onAuthenticated}/>;if(authMode==='cognito'&&pendingCognito)return <CognitoConsentPage idToken={pendingCognito.idToken} email={pendingCognito.email} onAuthenticated={onAuthenticated}/>;if(authMode==='cognito')return <CognitoSignInPage cognito={cognitoConfig||undefined} initialError={error}/>;return <main className="panel"><h1>Sign-in configuration error</h1><p role="alert">The server must use local_identity or cognito authentication.</p></main>}
 
 return <div className="shell"><header><a href="/" className="brand">◈ <strong>Voice<span>Defense</span></strong><small>ALIGN RESEARCH</small></a><span className="badge">STUDENT WORKSPACE</span><button onClick={()=>task(async()=>{await api('/voice/logout',{method:'POST'});setUser(null);setPendingCognito(null);setSession(null);window.history.replaceState(null,'','/')})}>Sign out</button></header><main>
 {error&&<p className="error" role="alert">{error}</p>}{notice&&<p className="success" role="status">{notice}</p>}
 {!accepted&&<section className="panel consent"><h2>Before you begin</h2><p>{authMode==='cognito'?'Your sign-in email is verified by Cognito. This activity stores your report, recorded voice, transcript, and session history. Use synthetic project material.': 'This activity stores your report, recorded voice, and transcript in your local student workspace. Use a project and avoid personal information.'}</p>{authMode==='cognito'&&<><label>Student ID<input value={studentId} onChange={e=>setStudentId(e.target.value)} autoComplete="off" autoCapitalize="none" maxLength={80} required/></label><label>Email<input value={user.email||''} readOnly/></label></>}<label className="checkbox"><input type="checkbox" checked={consent} onChange={e=>setConsent(e.target.checked)}/>I authorize recording when I press Start Recording and confirm I am using synthetic material.</label><button className="primary" disabled={!consent||busy||(authMode==='cognito'&&!studentId.trim())} onClick={()=>task(authorize)}>Continue to my defense</button></section>}
 {accepted&&!session&&<><span className="eyebrow">CSE 576 · YOUR ASSIGNED PROJECT</span><h1>Your project has a story.</h1><p className="muted">Upload your report, then explain the thinking behind it—entirely by voice.</p><div className="cards">{projects.map(p=><button className="project-card" key={p.id} onClick={()=>task(async()=>setProject(await api(`/projects/${p.id}`)))}><span className="eyebrow">ASSIGNED PROJECT</span><h3>{p.title}</h3><small>{p.artifact_count} uploaded papers</small><span>Open project ↗</span></button>)}</div>
 {project&&<section className="panel"><h2>{project.title}</h2><p> Extraction preserves page/line citations and indexes project-scoped evidence.</p><label className="upload"><span>Choose project report</span><input className="sr-only" aria-label="Upload project report" disabled={busy} type="file" accept=".pdf,.md,.txt,.py,.js,.ts,.json" onChange={e=>{
 const f=e.target.files?.[0];if(!f)return;
 const projectId=project.id;setSelectedReport({projectId,name:f.name,status:'uploading'});
 void task(async()=>{try{
  const data=new FormData();data.append('file',f);const uploaded=await api<{id:string}>(`/projects/${projectId}/artifacts`,{method:'POST',body:data});
  setProject(await api(`/projects/${projectId}`));await refresh();
  setSelectedReport({projectId,name:f.name,artifactId:uploaded.id,status:'ready'});setNotice('Report extracted and indexed. Ready for defense.');
 }catch(error){setSelectedReport({projectId,name:f.name,status:'failed'});throw error}});
 e.target.value='';
 }}/></label>{selectedReport&&selectedReport.projectId===project.id?<p role="status" className="artifact">Selected file: <strong>{selectedReport.name}</strong> <span className="badge">{selectedReport.status==='uploading'?'Uploading & processing…':selectedReport.status==='ready'?'Uploaded · Ready for defense':'Upload failed · choose again'}</span></p>:<p className="muted">No file selected.</p>}<button className="primary" disabled={busy||selectedReport?.projectId!==project.id||selectedReport?.status!=='ready'} onClick={()=>task(async()=>{const s=await api<Session>(`/projects/${project.id}/interviews?artifact_id=${encodeURIComponent(selectedReport?.artifactId||'')}`,{method:'POST'});await loadSession(s.id);await refresh()})}>Begin / resume voice defense →</button></section>}
 <section className="panel"><h2>Your defense history</h2>{records.length===0&&<p>No interviews yet.</p>}{records.map(r=><button className="session-row" key={r.id} disabled={busy} onClick={()=>task(()=>r.can_resume?resumeSession(r.id):loadSession(r.id))}><strong>{r.project_title}</strong><span>{r.turns} / {r.question_limit??6} answers</span><span className="badge">{r.status==='active'?'In progress':r.status}</span><span>{r.can_resume?'Resume →':'Open →'}</span></button>)}</section></>}
 {accepted&&session&&<><button className="back" onClick={()=>task(async()=>{setSession(null);window.history.replaceState(null,'','/');await refresh()})}>← Back to workspace</button><div className="heading"><div><span className="eyebrow">INDIVIDUAL VOICE DEFENSE</span><h1>{session.status==='completed'?'Defense complete.':'Reason it through.'}</h1></div><span className="badge">{session.answered??session.history?.length??turns.length} / {session.question_limit} responses · {session.status}</span></div><p className="muted">{session.provider}</p>{session.report_name&&<p>Selected report: <strong>{session.report_name}</strong></p>}
 {session.can_resume&&<p className="muted">Complete all six answers to finish. Submitted answers are saved so you can leave and resume. Submit your current recording before closing.</p>}
 {session.status==='incomplete'&&<section className="panel"><h2>Assessment unfinished</h2><p>Your saved answers are retained. Resume to finish the remaining questions.</p><button className="primary" disabled={busy} onClick={()=>task(()=>resumeSession(session.id))}>Resume assessment</button></section>}
 {session.status==='question_retry'&&<section className="panel"><h2>Preparing your next paper-based probe</h2><p>{session.generation_error||'The app could not prepare a question from the paper yet. Your saved work is retained; retry the whole-paper analysis.'}</p><button className="primary" disabled={busy} onClick={()=>task(()=>resumeSession(session.id))}>Retry question preparation</button></section>}
 {session.current_question&&<section id="current-question" className="question"><span className="eyebrow">LISTEN TO YOUR NEXT QUESTION</span><h2>{session.current_question.text}</h2><VoiceAnswer key={session.current_question.id} sid={session.id} question={session.current_question} savedTurn={turns.find(t=>t.question_id===session.current_question?.id&&t.status!=='completed')} ttsName={config.tts} onComplete={()=>loadSession(session.id)}/></section>}
 {session.status==='completed'&&session.artifact_id&&<button className="primary" disabled={busy} onClick={()=>task(async()=>{const next=await api<Session>(`/projects/${session.project_id}/interviews?artifact_id=${encodeURIComponent(session.artifact_id||'')}`,{method:'POST'});await loadSession(next.id);await refresh()})}>Begin another assessment for this report</button>}
 {session.status==='completed'&&<section className="panel completion"><div className="report-header"><span className="complete-icon">✓</span><h2>Your interview report</h2><p>This formative feedback reflects the reasoning in your answers and the evidence in your paper. It is not a grade.</p></div><div className="report-content">
  <h3>What went well</h3>{session.feedback?.strengths?.length?<ul>{session.feedback.strengths.map((item:any,i:number)=><li key={`strength-${i}`}><strong>Question {item.question_number}:</strong> {item.observation}</li>)}</ul>:session.feedback?.strengths?<p>No answer fully addressed its paper-based probe this time. Review the improvement steps below for a starting point.</p>:<p>A detailed report is unavailable for this earlier interview, but your saved answers remain available below.</p>}
  <h3>Areas to strengthen</h3>{session.feedback?.areas_to_strengthen?.length?<ul>{session.feedback.areas_to_strengthen.map((item:any,i:number)=><li key={`gap-${i}`}><strong>Question {item.question_number}:</strong> {item.gap}</li>)}</ul>:session.feedback?.areas_to_strengthen?<p>No specific reasoning gaps were recorded.</p>:<p>No gap summary is available for this interview.</p>}
  <h3>How to improve</h3>{session.feedback?.improvement_steps?.length?<ul>{session.feedback.improvement_steps.map((item:any,i:number)=><li key={`step-${i}`}><strong>Question {item.question_number}:</strong> {item.recommendation}</li>)}</ul>:<p>Use a specific result from the paper, explain how it supports your claim, and note any relevant uncertainty.</p>}
  <p className="muted">These are provisional observations from the interview, not a grade or a substitute for instructor feedback.</p></div></section>}
 <section className="panel"><h2>Your recorded answers</h2>{turns.map(t=><article className="turn" key={t.id}><span className="badge">{t.status} · {t.duration.toFixed(1)}s</span><h3>{t.question}</h3><audio controls preload="metadata" aria-label="Saved student audio" src={`/api/voice/turns/${t.id}/audio?format=wav`}/><p className="transcript">{t.transcript||'Transcript not yet available.'}</p><small>{t.stt_provider} · {t.stt_model}</small>{t.error_code&&<p className="error">{t.audio_diagnostics?.digital_silence?'No microphone signal was captured. This saved recording is silent; use Retake failed answer above.':t.error_code==='no_clear_speech_audio_retained'?'No clear speech was detected. Play this recording, then retake with a complete spoken answer.':t.error_code.replaceAll('_',' ')}</p>}{t.status!=='completed'&&t.status!=='deleted'&&<button disabled={busy} onClick={()=>task(async()=>{await api(`/voice/turns/${t.id}/process`,{method:'POST'});await loadSession(session.id)})}>Retry saved audio processing</button>}
 </article>)}</section></>}
 </main></div>
}
const container=document.getElementById('root');if(container)createRoot(container).render(<App/>);
