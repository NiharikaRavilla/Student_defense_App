import React,{useEffect,useRef,useState} from 'react';
import {captureOptions,monitorInput,type InputMonitor,type MeterState} from './recordingAudio';

export function MicrophoneCheck({device,processing,disabled,onActive}:{device:string;processing:boolean;disabled:boolean;onActive:(active:boolean)=>void}){
 const [active,setActive]=useState(false),[busy,setBusy]=useState(false),[peak,setPeak]=useState(0),[heard,setHeard]=useState(false),[state,setState]=useState<MeterState>('closed'),[track,setTrack]=useState(''),[error,setError]=useState('');
 const stream=useRef<MediaStream|null>(null),monitor=useRef<InputMonitor|null>(null),mounted=useRef(true);
 function stop(){monitor.current?.();monitor.current=null;stream.current?.getTracks().forEach(t=>t.stop());stream.current=null;if(mounted.current){setActive(false);setPeak(0)}onActive(false)}
 useEffect(()=>{mounted.current=true;return()=>{mounted.current=false;stop()}},[]);
 async function start(){
  if(!navigator.mediaDevices?.getUserMedia){setError('Microphone access is unavailable. Use localhost or HTTPS in Chrome/Edge.');return}
  setError('');setHeard(false);setBusy(true);onActive(true);
  try{
   const media=await navigator.mediaDevices.getUserMedia(captureOptions(device,processing));
   if(!mounted.current){media.getTracks().forEach(t=>t.stop());return}
   stream.current=media;const input=media.getAudioTracks?.()[0];
   setTrack(input?`${input.label||'Selected microphone'} · ${input.readyState} · ${input.enabled===false?'browser input disabled':input.muted?'browser reports input muted':'input not muted'}`:'Selected microphone');
   if(input){input.onmute=()=>setTrack(`${input.label} · browser reports input muted`);input.onunmute=()=>setTrack(`${input.label} · input not muted`);input.onended=()=>{setError('The microphone stream ended. Reconnect the device and retry.');stop()}}
   monitor.current=monitorInput(media,value=>{setPeak(value);if(value>0.0001)setHeard(true)},setState);setActive(true);
  }catch(e){stop();const name=(e as DOMException).name;setError(name==='NotAllowedError'?'The browser or Windows denied microphone access. Allow this site and desktop apps to use the microphone.':'Could not open this microphone. Choose another input and retry.')}
  finally{if(mounted.current)setBusy(false)}
 }
 return <section className="mic-check"><h3>Check your microphone first</h3><p>This test activates only the selected microphone and its input meter.</p>{!active?<button onClick={start} disabled={disabled||busy}>Start microphone check</button>:<><button onClick={stop}>Stop microphone check</button><p>{track}</p><meter aria-label="Microphone check input level" min={0} max={1} value={Math.min(1,peak*4)}/><p role="status">{state==='running'?(heard?'Input signal detected. Stop the check, then record your answer.':'The meter is running, but this microphone is providing no signal. Try another input or the Windows microphone test.'):state==='suspended'?'The browser paused the input meter. Select Enable input meter below.':'The live input meter is unavailable in this browser.'}</p>{state==='suspended'&&<button onClick={()=>{void monitor.current?.resume().catch(()=>setError('The browser could not resume the meter. Try a new Chrome/Edge tab.'))}}>Enable input meter</button>}</>}{error&&<p className="error" role="alert">{error}</p>}</section>
}
