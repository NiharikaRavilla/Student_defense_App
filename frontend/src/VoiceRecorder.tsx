import React,{useEffect,useRef,useState} from 'react';
import {api,type Question,type Turn} from './api';
import {createTTS,type TTSProvider} from './tts';
import {preparePreview,monitorInput,captureOptions,type Signal,type InputMonitor,type MeterState} from './recordingAudio';
import {MicrophoneCheck} from './MicrophoneCheck';
import './recordingAudio.css';

export function microphoneError(error:unknown){const name=(error as DOMException)?.name;return name==='NotAllowedError'?'Microphone permission was denied. Enable access in your browser and retry.':name==='NotFoundError'?'No microphone found. Connect one and retry.':name==='NotReadableError'?'The microphone is busy or unavailable. Close other recording apps and retry.':'Could not record audio. Check your microphone and browser support.'}
function mutedPreference(){try{return window.localStorage.getItem('voice-muted')==='true'}catch{return false}}

export function VoiceAnswer({sid,question,onComplete,ttsName='browser',savedTurn}:{sid:string;question:Question;onComplete:()=>Promise<void>;ttsName?:string;savedTurn?:Turn}){
 const [speech,setSpeech]=useState('Ready'),[muted,setMuted]=useState(mutedPreference),[recording,setRecording]=useState(false),[seconds,setSeconds]=useState(0),[blob,setBlob]=useState<Blob|null>(null),[preview,setPreview]=useState<Blob|null>(null),[url,setUrl]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState(''),[signal,setSignal]=useState<Signal|null>(null),[level,setLevel]=useState(0),[devices,setDevices]=useState<MediaDeviceInfo[]>([]),[device,setDevice]=useState(''),[inputName,setInputName]=useState('Default microphone'),[retaking,setRetaking]=useState(false);
 const [processing,setProcessing]=useState(false),[checking,setChecking]=useState(false),[meterState,setMeterState]=useState<MeterState>('closed'),[receivedSignal,setReceivedSignal]=useState(false);
 const recorder=useRef<MediaRecorder|null>(null),stream=useRef<MediaStream|null>(null),timer=useRef<ReturnType<typeof setInterval>|null>(null),chunks=useRef<Blob[]>([]),tts=useRef<TTSProvider>(createTTS(ttsName)),key=useRef(crypto.randomUUID()),playback=useRef<Record<string,unknown>>({}),mounted=useRef(true),requesting=useRef(false),cancelled=useRef(false),stopMeter=useRef<InputMonitor|null>(null),player=useRef<HTMLAudioElement|null>(null);
 const alreadySaved=!!savedTurn&&!retaking;
 const stopTracks=()=>{stopMeter.current?.();stopMeter.current=null;stream.current?.getTracks().forEach(t=>t.stop());stream.current=null;if(timer.current)clearInterval(timer.current);timer.current=null};
 async function listDevices(){try{if(navigator.mediaDevices?.enumerateDevices)setDevices((await navigator.mediaDevices.enumerateDevices()).filter(d=>d.kind==='audioinput'))}catch{setError('Microphones could not be listed. Check browser permissions.')}}
 function speak(){if(recording||busy)return;player.current?.pause();playback.current={provider:ttsName,played_at:Date.now()/1000,muted,speech_completed:false};tts.current.speak(question.text,state=>{if(mounted.current){setSpeech(state);if(state==='Ready to record')playback.current.speech_completed=true}})}
 useEffect(()=>{mounted.current=true;tts.current=createTTS(ttsName);if(!muted&&!savedTurn)speak();void listDevices();return()=>{mounted.current=false;cancelled.current=true;tts.current.cancel();if(recorder.current?.state==='recording')recorder.current.stop();stopTracks()}},[question.id,ttsName]);
 useEffect(()=>{if(!preview){setUrl('');return}const object=URL.createObjectURL(preview);setUrl(object);return()=>URL.revokeObjectURL(object)},[preview]);
 async function start(){
  setError('');if(!navigator.mediaDevices?.getUserMedia||typeof MediaRecorder==='undefined'){setError('This browser does not support microphone recording. Use a current browser on localhost or HTTPS.');return}
  if(requesting.current||recording||alreadySaved||checking)return;
  requesting.current=true;cancelled.current=false;setBusy(true);tts.current.cancel();player.current?.pause();setSpeech('Question playback stopped');
  try{
   const media=await navigator.mediaDevices.getUserMedia(captureOptions(device,processing));
   if(!mounted.current||cancelled.current){media.getTracks().forEach(t=>t.stop());return}
   stream.current=media;setInputName(media.getAudioTracks?.()[0]?.label||'Selected microphone');void listDevices();
   setReceivedSignal(false);
   stopMeter.current=monitorInput(media,peak=>{if(mounted.current){setLevel(peak);if(peak>0.0001)setReceivedSignal(true)}},setMeterState);
   const mime=['audio/webm;codecs=opus','audio/ogg;codecs=opus','audio/mp4'].find(t=>MediaRecorder.isTypeSupported(t));
   const r=new MediaRecorder(media,mime?{mimeType:mime}:undefined);recorder.current=r;chunks.current=[];setBlob(null);setPreview(null);setSignal(null);setSeconds(0);key.current=crypto.randomUUID();
   r.ondataavailable=e=>{if(e.data.size)chunks.current.push(e.data)};
   r.onstop=async()=>{
    stopTracks();if(!mounted.current)return;setRecording(false);setBusy(true);setLevel(0);
    const raw=new Blob(chunks.current,{type:r.mimeType||'audio/webm'});setBlob(raw);
    try{const ready=await preparePreview(raw);if(mounted.current){setPreview(ready.wav);setSignal(ready.signal);if(ready.signal.silent)setError('No microphone signal was captured. Check the microphone mute switch and selected input, then retake.')}}
    catch{if(mounted.current){setPreview(raw);setSignal(null);setError('The browser could not check this recording. Try Play to review it; retake with a current browser if playback fails.')}}
    finally{if(mounted.current)setBusy(false)}
   };
   r.onerror=()=>{stopTracks();if(mounted.current){setRecording(false);setError('Audio capture failed. Retake your answer.')}};
   await new Promise(resolve=>setTimeout(resolve,200));if(!mounted.current||cancelled.current){stopTracks();return}
   r.start(250);setRecording(true);timer.current=setInterval(()=>setSeconds(s=>{if(s>=299){r.stop();return 300}return s+1}),1000);
  }catch(e){stopTracks();setError(microphoneError(e))}finally{requesting.current=false;if(mounted.current)setBusy(false)}
 }
 function stop(){if(recorder.current?.state==='recording')recorder.current.stop()}
 function retake(){tts.current.cancel();player.current?.pause();setBlob(null);setPreview(null);setSignal(null);setSeconds(0);setError('');setRetaking(!!savedTurn)}
 async function play(){tts.current.cancel();try{await player.current?.play()}catch{setError('Playback could not start. Check the speaker/output device, or download the recording to listen.')}}
 async function submit(){if(!blob||busy||alreadySaved||signal?.silent)return;setBusy(true);setError('');tts.current.cancel();player.current?.pause();try{
  const data=new FormData();data.append('file',blob,'answer.audio');data.append('question_id',question.id);data.append('request_id',key.current);data.append('playback',JSON.stringify(playback.current));
  if(retaking)data.append('replace_failed','true');
  const turn=await api<Turn>(`/voice/sessions/${sid}/audio`,{method:'POST',body:data});setRetaking(false);
  await api(`/voice/turns/${turn.id}/process`,{method:'POST'});await onComplete();
 }catch(e){setError((e as Error).message);await onComplete()}finally{if(mounted.current)setBusy(false)}}
 return <section className="voice-answer"><div className="speech-controls"><button onClick={speak} disabled={recording||busy}>↻ Replay Question</button><button onClick={()=>{tts.current.cancel();try{window.localStorage.setItem('voice-muted',String(!muted))}catch{}setMuted(!muted);setSpeech(!muted?'Muted':'Ready')}} disabled={recording||busy}>{muted?'Unmute question':'Mute question'}</button><span role="status">{speech}</span></div>
 <label>Microphone<select aria-label="Microphone" value={device} onChange={e=>setDevice(e.target.value)} disabled={recording||busy||checking}><option value="">Default microphone</option>{devices.map((d,i)=><option key={d.deviceId||i} value={d.deviceId}>{d.label||`Microphone ${i+1}`}</option>)}</select></label>
 <MicrophoneCheck device={device} processing={processing} disabled={recording||busy} onActive={active=>{if(active){tts.current.cancel();player.current?.pause()}setChecking(active)}}/>
 {alreadySaved?<div className="notice"><div><strong>Your audio is saved.</strong><p>{savedTurn?.audio_diagnostics?.digital_silence?'This recording contains silence. Select a working microphone and retake your answer.':savedTurn?.error_code==='no_clear_speech_audio_retained'?'Audio was captured, but clear speech could not be recognized. Play the recording below, then retake your answer.':'Use the saved recording below to listen or retry processing.'}</p>{savedTurn?.can_replace_audio&&<button className="primary" disabled={busy} onClick={retake}>Retake failed answer</button>}</div></div>:<div className={'recorder '+(recording?'is-recording':'')}><div className="mic-orb">{recording?'●':'♩'}</div><strong>{recording?'Recording your answer':'Your voice. Your reasoning.'}</strong><p>{recording?`Microphone: ${inputName}`:'Start recording when you are ready. Your microphone is off.'}</p><meter aria-label="Microphone input level" min={0} max={1} value={Math.min(1,level*4)}/>{recording&&<p role="status">{meterState!=='running'?'The input meter is paused or unavailable; this alone does not prove the recording is silent.':receivedSignal?'Microphone signal detected; pauses are normal':seconds>=3?'No input signal from the selected microphone. Use the microphone check or try another input.':'Speak and check that the input meter moves.'}</p>}<time aria-label="Recording duration">{String(Math.floor(seconds/60)).padStart(2,'0')}:{String(seconds%60).padStart(2,'0')}</time><div className="buttons">{recording?<button className="danger" onClick={stop}>■ Stop Recording</button>:<button className="primary" onClick={start} disabled={busy||!!blob||checking}>● Start Recording</button>}</div></div>}
 {url&&<div className="audio-review"><h3>Review your recording</h3><audio ref={player} aria-label="Review recorded answer" controls preload="auto" src={url} onError={()=>setError('This recording could not play. Try downloading it, or retake with a different microphone/browser.')} onPlay={()=>tts.current.cancel()}/><div className="buttons"><button onClick={play} disabled={busy}>▶ Play my recording</button><a href={url} download={preview?.type==='audio/wav'?'answer.wav':'answer.webm'}>Download recording</a></div>{signal&&<small>{signal.duration.toFixed(1)} seconds · {signal.silent?'No microphone signal captured':signal.rms<0.0005?'Very quiet audio—check playback before submitting':'Audio signal detected'}</small>}{!alreadySaved&&<div className="buttons"><button disabled={busy} onClick={retake}>Retake</button><button className="primary" disabled={busy||signal?.silent} onClick={submit}>Submit Audio Answer →</button></div>}<small>Your original recording is saved on submission.</small></div>}
 {busy&&<p role="status">{requesting.current?'Waiting for microphone permission…':blob&&!signal&&!alreadySaved?'Preparing audio preview…':'Saving audio, transcribing and preparing the next question…'}</p>}{error&&<div role="alert" className="error">{error}</div>}
 </section>
}
