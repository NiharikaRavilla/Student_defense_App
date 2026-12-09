import React,{useState} from 'react';
import {api} from './api';

type CognitoUser={id:string;name:string;role:string;email:string;consented:boolean};

export function CognitoConsentPage({idToken,email,onAuthenticated}:{idToken:string;email:string;onAuthenticated:(user:CognitoUser)=>Promise<void>}){
 const [studentId,setStudentId]=useState(''),[consent,setConsent]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState('');
 return <main className="login"><div><span className="eyebrow">ALIGN · PROJECT DEFENSE</span><h1>Explain the work.<br/><em>Speak your reasoning.</em></h1><p>A voice-first space to defend project decisions, connect claims to evidence, and make understanding visible.</p><div className="flow">LISTEN <span>→</span> EXPLAIN <span>→</span> REFLECT</div></div>
  <section className="panel consent"><h2>Before you begin</h2><p>Your sign-in email is verified by Cognito. This activity stores your report, recorded voice, transcript, and session history. Use synthetic project material.</p>
   <form onSubmit={async e=>{
    e.preventDefault();setError('');setBusy(true);
    try{
     const user=await api<CognitoUser>('/auth/cognito-session',{method:'POST',body:JSON.stringify({id_token:idToken,student_id:studentId,accepted:true})});
     await onAuthenticated(user);
    }catch(e){setError((e as Error).message)}finally{setBusy(false)}
   }}>
    <label>Student ID<input value={studentId} onChange={e=>setStudentId(e.target.value)} required maxLength={80} autoComplete="off" autoCapitalize="none"/></label>
    <label>Email<input value={email} readOnly/></label>
    <label className="checkbox"><input type="checkbox" required checked={consent} onChange={e=>setConsent(e.target.checked)}/>I authorize recording when I press Start Recording and confirm I am using synthetic material.</label>
    <button className="primary" disabled={busy||!consent}>{busy?'Please wait…':'Continue to my defense →'}</button>
    {error&&<p role="alert" className="error">{error}</p>}
   </form>
  </section>
 </main>;
}
