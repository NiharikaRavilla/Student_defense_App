"""Run daily through Task Scheduler/cron. Audio only; transcripts need separate authorized retention decisions."""
import os,time,uuid
from pathlib import Path
from dotenv import load_dotenv
from sqlalchemy import select
from backend.db import database
from backend.voice_models import VoiceTurn,AccessEvent
from backend.audio import PrivateLocalStore

def main():
    root=Path(__file__).resolve().parents[1];os.chdir(root);load_dotenv(root/'.env')
    days=int(os.getenv('AUDIO_RETENTION_DAYS','30'))
    if days<1: raise SystemExit('AUDIO_RETENTION_DAYS must be positive.')
    _,Session=database()
    store=PrivateLocalStore(os.getenv('AUDIO_STORAGE_PATH','runtime/private-audio'))
    count=0
    with Session.begin() as db:
        for turn in db.scalars(select(VoiceTurn).where(VoiceTurn.submitted_at<time.time()-days*86400,VoiceTurn.status!='deleted')):
            store.delete(turn.storage_key);turn.status='deleted';count+=1
            for prior in turn.result.get('prior_recordings',[]):store.delete(prior['storage_key'])
            db.add(AccessEvent(id=str(uuid.uuid4()),actor_id='retention-job',target_id=turn.id,action='retention_audio_deleted',timestamp=time.time()))
    print('Expired audio deleted:',count,'; transcripts retained for authorized review.')

if __name__=='__main__':main()
