from pathlib import Path
p=Path(__file__).resolve().parents[1]/'frontend/src/VoiceRecorder.tsx'
s=p.read_text(encoding='utf-8')
s=s.replace("{muted?'Unmute':'Mute'}","{muted?'Unmute question':'Mute question'}")
s=s.replace('disabled={recording||busy}><option','disabled={recording||busy||checking}><option')
marker=' {alreadySaved?'
panel=''' <label className="checkbox"><input type="checkbox" checked={processing} onChange={e=>setProcessing(e.target.checked)} disabled={recording||busy||checking}/>Reduce background noise (leave off while troubleshooting)</label>
 <MicrophoneCheck device={device} processing={processing} disabled={recording||busy} onActive={active=>{if(active){tts.current.cancel();player.current?.pause()}setChecking(active)}}/>
'''
s=s.replace(marker,panel+marker)
s=s.replace("level>0.0001?'Microphone signal detected':seconds>=3?'No input signal. Check microphone mute and the selected device.':'Speak and check that the input meter moves.'", "meterState!=='running'?'The input meter is paused or unavailable; this alone does not prove the recording is silent.':level>0.0001?'Microphone signal detected':seconds>=3?'No input signal from the selected microphone. Use the microphone check or try another input.':'Speak and check that the input meter moves.'")
s=s.replace('disabled={busy||!!blob}>● Start Recording','disabled={busy||!!blob||checking}>● Start Recording')
p.write_text(s,encoding='utf-8')
