"""Explicit one-time, free model download into THIS app; runtime transcription stays offline."""
from pathlib import Path
import os
root=Path(__file__).resolve().parents[1]
os.chdir(root)
from dotenv import load_dotenv
load_dotenv(root/'.env.local')
os.environ['HF_HOME']=str(root/'runtime/huggingface')
from faster_whisper import WhisperModel
model=WhisperModel(os.getenv('STT_MODEL','base.en'),device=os.getenv('STT_DEVICE','cpu'),compute_type='int8',download_root=str(root/'runtime/models'))
print('Local Whisper model ready. No transcription API or paid inference used.')
