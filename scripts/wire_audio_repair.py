from pathlib import Path
root=Path(__file__).resolve().parents[1]
(root/'frontend/src/VoiceAnswer.tsx').write_text("export {VoiceAnswer,microphoneError} from './VoiceRecorder';\n",encoding='utf-8')
p=root/'frontend/src/main.tsx';s=p.read_text(encoding='utf-8')
s=s.replace('<section className="question">','<section id="current-question" className="question">')
s=s.replace('question={session.current_question} ttsName=',"question={session.current_question} savedTurn={turns.find(t=>t.question_id===session.current_question?.id&&t.status!=='completed')} ttsName=")
s=s.replace('preload="none" aria-label="Saved student audio" src={`/api/voice/turns/${t.id}/audio`}', 'preload="metadata" aria-label="Saved student audio" src={`/api/voice/turns/${t.id}/audio?format=wav`}')
s=s.replace("{t.error_code.replaceAll('_',' ')}", "{t.audio_diagnostics?.digital_silence?'No microphone signal was captured. This saved recording is silent; use Retake failed answer above.':t.error_code.replaceAll('_',' ')}")
p.write_text(s,encoding='utf-8')
