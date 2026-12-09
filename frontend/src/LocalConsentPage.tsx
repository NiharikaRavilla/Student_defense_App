import React,{useState} from 'react';
import {api} from './api';

type LocalStudent={id:string;name:string;role:string;email:string;consented:boolean};

export function LocalConsentPage({onAuthenticated}:{onAuthenticated:(user:LocalStudent)=>Promise<void>}){
 const [busy,setBusy]=useState(false),[error,setError]=useState('');
 return <main className="login"><div><span className="eyebrow">ALIGN · PROJECT DEFENSE</span><h1>Explain the work.<br/><em>Speak your reasoning.</em></h1><p>A voice-first space to defend project decisions, connect claims to evidence, and make understanding visible.</p><div className="flow">LISTEN <span>→</span> EXPLAIN <span>→</span> REFLECT</div></div>
  <section className="panel consent"><h2>Before you begin</h2><p>This local demo uses your student ID as your record identifier and stores the email you provide with your work. Your paper, voice recordings, transcripts, and session history are saved locally. Student ID and email are self-reported and are not verified.</p><p>If the operator enables external LLM processing, report text and transcripts may be sent to the configured provider. Use synthetic project material only.</p>
   <form onSubmit={async e=>{
    e.preventDefault();setError('');const form=new FormData(e.currentTarget);
    setBusy(true);try{
     const user=await api<LocalStudent>('/auth/local-session',{method:'POST',body:JSON.stringify({student_id:form.get('student_id'),email:form.get('email'),accepted:true})});
     await onAuthenticated(user);
    }catch(e){setError((e as Error).message)}finally{setBusy(false)}
   }}>
    <label>Student ID<input name="student_id" required maxLength={80} autoComplete="off" autoCapitalize="none" spellCheck={false}/></label>
    <label>Email ID<input name="email" type="email" required maxLength={254} autoComplete="email" autoCapitalize="none" spellCheck={false}/></label>
    <label className="checkbox"><input type="checkbox" required/>I consent to this demo storing my project, recording, transcript, and session history. I confirm I’m using synthetic project material.</label>
    <button className="primary" disabled={busy}>{busy?'Please wait…':'Continue to my defense →'}</button>
    {error&&<p role="alert" className="error">{error}</p>}
   </form>
  </section>
 </main>;
}
