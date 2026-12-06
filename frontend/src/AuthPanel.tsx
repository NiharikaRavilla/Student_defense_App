import React,{useState} from 'react';
import {api} from './api';

export function AuthPanel({onAuthenticated}:{onAuthenticated:(user:{id:string;name:string;role:string})=>Promise<void>}){
 const [register,setRegister]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState('');
 return <main className="login"><div><span className="eyebrow">ALIGN · PROJECT DEFENSE</span><h1>Explain the work.<br/><em>Speak your reasoning.</em></h1><p>A voice-first space to defend project decisions, connect claims to evidence, and make understanding visible.</p><div className="flow">LISTEN <span>→</span> EXPLAIN <span>→</span> REFLECT</div></div>
 <section className="panel"><h2>{register?'Create your student account':'Welcome to Voice Defense'}</h2><p>{register?'Use your ASU ID as your username and choose your own password.':'Sign in with your ASU ID and the password you created.'}</p><form key={String(register)} onSubmit={async e=>{
  e.preventDefault();setError('');const form=new FormData(e.currentTarget);
  if(register&&form.get('password')!==form.get('confirm_password')){setError('Passwords do not match.');return}
  setBusy(true);try{const user=await api<{id:string;name:string;role:string}>(register?'/auth/register':'/auth/login',{method:'POST',body:JSON.stringify(Object.fromEntries(form))});await onAuthenticated(user)}catch(e){setError((e as Error).message)}finally{setBusy(false)}
 }}><label>ASU ID<input name="username" autoComplete="username" required maxLength={80} autoCapitalize="none" spellCheck={false}/></label><label>{register?'Choose a password':'Password'}<input name="password" type="password" autoComplete={register?'new-password':'current-password'} required maxLength={200}/></label>{register&&<label>Confirm password<input name="confirm_password" type="password" autoComplete="new-password" required maxLength={200}/></label>}<button className="primary" disabled={busy}>{busy?'Please wait…':register?'Create account & continue →':'Sign in →'}</button>{error&&<p role="alert" className="error">{error}</p>}</form>
 <button type="button" disabled={busy} onClick={()=>{setRegister(!register);setError('')}}>{register?'Already have an account? Sign in':'First time here? Create student account'}</button></section></main>
}
