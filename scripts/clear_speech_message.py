from pathlib import Path
root=Path(__file__).resolve().parents[1]
p=root/'frontend/src/main.tsx';s=p.read_text(encoding='utf-8')
s=s.replace(":t.error_code.replaceAll('_',' ')}",":t.error_code==='no_clear_speech_audio_retained'?'No clear speech was detected. Play this recording, then retake with a complete spoken answer.':t.error_code.replaceAll('_',' ')}")
p.write_text(s,encoding='utf-8')
p=root/'frontend/src/VoiceRecorder.tsx';s=p.read_text(encoding='utf-8')
s=s.replace("'Use the saved recording below to listen or retry processing.'","savedTurn?.error_code==='no_clear_speech_audio_retained'?'Audio was captured, but clear speech could not be recognized. Play the recording below, then retake your answer.':'Use the saved recording below to listen or retry processing.'")
p.write_text(s,encoding='utf-8')
