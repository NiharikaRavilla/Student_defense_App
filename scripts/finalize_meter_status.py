from pathlib import Path
root=Path(__file__).resolve().parents[1]
p=root/'frontend/src/MicrophoneCheck.tsx';s=p.read_text(encoding='utf-8').replace("(peak>0.0001?'Input signal detected.","(heard?'Input signal detected.");p.write_text(s,encoding='utf-8')
p=root/'frontend/src/VoiceRecorder.tsx';s=p.read_text(encoding='utf-8').replace("level>0.0001?'Microphone signal detected'","receivedSignal?'Microphone signal detected; pauses are normal'");p.write_text(s,encoding='utf-8')
