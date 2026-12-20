import React,{useState} from 'react';
import {startCognitoLogin,type CognitoConfig} from './cognito';

export function CognitoSignInPage({cognito,initialError=''}:{cognito?:CognitoConfig;initialError?:string}){
 const [busy,setBusy]=useState(false),[error,setError]=useState('');
 return <main className="login"><div><span className="eyebrow">ALIGN · PROJECT DEFENSE</span><h1>Explain the work.<br/><em>Speak your reasoning.</em></h1><p>A voice-first space to defend project decisions, connect claims to evidence, and make understanding visible.</p><div className="flow">LISTEN <span>→</span> EXPLAIN <span>→</span> REFLECT</div></div><section className="panel"><h2>Welcome to Voice Defense</h2><p>Sign in with your authorized student account.</p><button className="primary" disabled={busy} onClick={()=>{setBusy(true);setError('');if(!cognito){setError('Cognito settings are missing on the server.');setBusy(false);return}void startCognitoLogin(cognito).catch(e=>{setError((e as Error).message);setBusy(false)})}}>{busy?'Connecting to secure sign-in…':'Continue to sign in →'}</button>{(error||initialError)&&<p role="alert" className="error">{error||initialError}</p>}<small>Sign-in is securely provided by Amazon Cognito.</small></section></main>;
}
