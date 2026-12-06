export interface TTSProvider{available:boolean;speak(text:string,onState:(state:string)=>void):void;cancel():void}
export class BrowserTTS implements TTSProvider{
 get available(){return typeof window!=='undefined'&&!!window.speechSynthesis&&typeof SpeechSynthesisUtterance!=='undefined'}
 speak(text:string,onState:(state:string)=>void){
  if(!this.available){onState('Speech unavailable. Read the displayed question.');return}
  this.cancel();const u=new SpeechSynthesisUtterance(text);u.lang='en-US';u.rate=.95;
  // Prefer an installed local voice when available.
  const voice=window.speechSynthesis.getVoices().find(v=>v.localService&&v.lang.startsWith('en'));if(voice)u.voice=voice;
  u.onstart=()=>onState('Speaking');u.onend=()=>onState('Ready to record');u.onerror=()=>onState('Playback blocked or unavailable. Select Replay Question, or read the question.');
  window.speechSynthesis.speak(u);
 }
 cancel(){if(this.available)window.speechSynthesis.cancel()}
}
export class SilentTTS implements TTSProvider{
 available=false;
 speak(_text:string,onState:(s:string)=>void){onState('Speech disabled. Read the displayed question.')}
 cancel(){}
}
export function createTTS(name='browser'):TTSProvider{return name==='none'?new SilentTTS():new BrowserTTS()}
