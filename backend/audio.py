"""Private local storage and independently configurable transcription providers."""
import hashlib
import io
import math
import os
from pathlib import Path
import wave
from typing import Protocol


class SilentAudioError(ValueError):
    pass


class NoSpeechDetectedError(ValueError):
    def __init__(self,signal):
        self.signal=signal
        super().__init__('No sufficiently clear speech was detected.')


def decoded_signal(data):
    """Decode container bytes to bounded mono PCM; this does not alter the stored original."""
    import numpy as np
    from faster_whisper.audio import decode_audio
    samples=decode_audio(io.BytesIO(data),sampling_rate=16000)
    if not len(samples) or len(samples)>16000*301:
        raise ValueError('Invalid recording duration')
    peak=float(np.max(np.abs(samples)));rms=float(np.sqrt(np.mean(samples*samples)))
    return samples,{'peak':peak,'rms':rms,'digital_silence':peak<=1e-7,'duration':len(samples)/16000}


def playable_wav(data):
    samples,_=decoded_signal(data)
    import numpy as np
    out=io.BytesIO()
    with wave.open(out,'wb') as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000)
        w.writeframes((np.clip(samples,-1,1)*32767).astype('<i2').tobytes())
    return out.getvalue()


class AudioStore(Protocol):
    def put(self,key:str,data:bytes)->None: ...
    def get(self,key:str)->bytes: ...
    def delete(self,key:str)->None: ...


class PrivateLocalStore:
    def __init__(self,root):
        self.root=Path(root).resolve()
        protected=Path(__file__).resolve().parents[2]/'Code'
        if self.root==protected or protected in self.root.parents:
            raise RuntimeError('Audio storage cannot use the original Code folder.')
        self.root.mkdir(parents=True,exist_ok=True,mode=0o700)

    def path(self,key):
        if not key or any(c not in '0123456789abcdef-' for c in key):
            raise ValueError('Invalid audio key')
        return self.root/key

    def put(self,key,data):
        # Generated storage keys only, never a client filename. Private server path.
        with self.path(key).open('xb') as f:
            os.chmod(f.name,0o600)
            f.write(data)

    def get(self,key): return self.path(key).read_bytes()
    def delete(self,key): self.path(key).unlink(missing_ok=True)


class SyntheticSTT:
    name='synthetic-test'
    model='pcm-tone-fixture-v1'
    def transcribe(self,data,mime):
        """Decode deterministic PCM fixtures; real microphone audio is deliberately rejected."""
        with wave.open(io.BytesIO(data),'rb') as wav:
            if wav.getsampwidth()!=2 or wav.getnchannels()!=1:
                raise ValueError('Synthetic WAV only')
            signal=wav.readframes(min(100,wav.getnframes()))
        if len(signal)<2:
            raise ValueError('No audio')
        marker=int.from_bytes(signal[:2],'little',signed=True)
        if marker==1200:
            return 'The transformer was better.'
        if marker==2400:
            return 'The comparison supports this decision because both models used the same held out evaluation data. However the baseline result and transformer evidence cannot establish universal superiority because domain shift affects the input distribution and uncertainty was not quantified in this experiment.'
        raise ValueError('Real recording requires STT_PROVIDER=whisper. Test adapter accepts synthetic fixtures only.')


class WhisperSTT:
    name='faster-whisper-local'
    def __init__(self):
        from faster_whisper import WhisperModel
        self.model=os.getenv('WHISPER_MODEL','base.en')
        self.engine=WhisperModel(self.model,device=os.getenv('WHISPER_DEVICE','cpu'),compute_type='int8',
            download_root=str(Path('runtime/models').resolve()),local_files_only=True)

    def transcribe(self,data,mime):
        samples,signal=decoded_signal(data)
        if signal['digital_silence']:
            raise SilentAudioError('The recording contains digital silence. Check the microphone and record again.')
        segments,_=self.engine.transcribe(samples,language='en',vad_filter=True,
            vad_parameters={'min_speech_duration_ms':100},condition_on_previous_text=False)
        text=' '.join(s.text.strip() for s in segments).strip()
        if not text and signal['duration']<=15:
            # Brief but real utterances can be removed by VAD. Try local decoding once,
            # accepting only confident speech; never promote noise into an assessment answer.
            retry,_=self.engine.transcribe(samples,language='en',vad_filter=False,
                condition_on_previous_text=False,temperature=0,beam_size=5)
            decoded=list(retry)
            if decoded and all(s.no_speech_prob<=.5 and s.avg_logprob>=-.8 and s.compression_ratio<=2.4 for s in decoded):
                text=' '.join(s.text.strip() for s in decoded).strip()
        if not text:
            raise NoSpeechDetectedError({**signal,'speech_detected':False})
        return text


def transcription_provider():
    selected=os.getenv('STT_PROVIDER','synthetic')
    if selected=='synthetic': return SyntheticSTT()
    if selected=='whisper': return WhisperSTT()
    raise RuntimeError('STT_PROVIDER must be synthetic or whisper; no external transcription is configured.')


def inspect_audio(data,mime):
    if not data or len(data)>20*1024*1024:
        raise ValueError('Audio must be nonempty and at most 20 MB.')
    allowed={'audio/webm','audio/ogg','audio/wav','audio/x-wav','audio/mp4'}
    mime=mime.split(';')[0].lower()
    if mime not in allowed: raise ValueError('Unsupported audio MIME type.')
    # Decode the media, rather than trusting extension or client duration.
    if data[:4]==b'RIFF' and data[8:12]==b'WAVE':
        with wave.open(io.BytesIO(data),'rb') as w:
            duration=w.getnframes()/w.getframerate()
    else:
        import av
        duration=0
        with av.open(io.BytesIO(data)) as media:
            for frame in media.decode(audio=0):
                duration+=frame.samples/frame.sample_rate
                if duration>300: break
    if not math.isfinite(duration) or not .1<=duration<=300:
        raise ValueError('Recording must last between 0.1 and 300 seconds.')
    return duration,mime
