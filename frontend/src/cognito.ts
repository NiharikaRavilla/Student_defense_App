import {api} from './api';

export type CognitoConfig={domain:string;client_id:string;redirect_uri:string};
const VERIFIER_KEY='cognito_pkce_verifier';
const STATE_KEY='cognito_oauth_state';

function base64Url(bytes:Uint8Array){
 let binary='';for(const byte of bytes)binary+=String.fromCharCode(byte);
 return btoa(binary).replace(/\+/g,'-').replace(/\//g,'_').replace(/=+$/,'');
}

function randomValue(size=32){
 const bytes=new Uint8Array(size);crypto.getRandomValues(bytes);return base64Url(bytes);
}

export async function startCognitoLogin(config:CognitoConfig){
 if(!config.domain||!config.client_id||!config.redirect_uri)throw new Error('Cognito settings are missing on the server.');
 const verifier=randomValue(48),state=randomValue();
 const digest=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(verifier));
 const challenge=base64Url(new Uint8Array(digest));
 sessionStorage.setItem(VERIFIER_KEY,verifier);sessionStorage.setItem(STATE_KEY,state);
 const url=new URL('/oauth2/authorize',`https://${config.domain}`);
 url.searchParams.set('client_id',config.client_id);url.searchParams.set('response_type','code');
 url.searchParams.set('scope','openid email profile');url.searchParams.set('redirect_uri',config.redirect_uri);
 url.searchParams.set('state',state);url.searchParams.set('code_challenge',challenge);url.searchParams.set('code_challenge_method','S256');
 window.location.assign(url.toString());
}

export async function completeCognitoLogin(config:CognitoConfig,code:string,state:string){
 const verifier=sessionStorage.getItem(VERIFIER_KEY),expectedState=sessionStorage.getItem(STATE_KEY);
 sessionStorage.removeItem(VERIFIER_KEY);sessionStorage.removeItem(STATE_KEY);
 if(!verifier||!expectedState||state!==expectedState)throw new Error('Cognito sign-in state did not match. Please try again.');
 const response=await fetch(`https://${config.domain}/oauth2/token`,{
  method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded'},
  body:new URLSearchParams({grant_type:'authorization_code',client_id:config.client_id,code,redirect_uri:config.redirect_uri,code_verifier:verifier})
 });
 if(!response.ok)throw new Error('Cognito could not complete sign-in. Check the app client callback and OAuth settings.');
 const tokens=await response.json() as {id_token?:string};
 if(!tokens.id_token)throw new Error('Cognito did not return an ID token.');
 await api('/auth/cognito-session',{method:'POST',body:JSON.stringify({id_token:tokens.id_token})});
}
