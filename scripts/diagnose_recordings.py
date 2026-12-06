"""Read-only local diagnostics; never uploads audio or prints transcript content."""
import io,sqlite3,traceback
from pathlib import Path
from dotenv import load_dotenv
import av

def main():
    root=Path(__file__).resolve().parents[1];load_dotenv(root/'.env')
    c=sqlite3.connect('file:'+str(root/'runtime/student-defense.db')+'?mode=ro',uri=True)
    rows=c.execute('select id,status,duration,mime_type,storage_key from voice_turns where status=? order by submitted_at desc',('transcription_failed',)).fetchall()
    print('Failed recordings:',len(rows))
    for row in rows[:2]:
        print('TURN',row[:4]);data=(root/'runtime/private-audio'/row[4]).read_bytes();print('Bytes:',len(data))
        try:
            with av.open(io.BytesIO(data)) as media:
                print('Streams:',[(s.type,s.codec_context.name,str(s.time_base)) for s in media.streams])
                frames=list(media.decode(audio=0));print('Decoded duration:',sum(f.samples/f.sample_rate for f in frames))
        except Exception:traceback.print_exc()
        try:
            from backend.audio import WhisperSTT
            result=WhisperSTT().transcribe(data,row[3]);print('Whisper succeeded; transcript characters:',len(result))
        except Exception:traceback.print_exc()

if __name__=='__main__':main()
