from pathlib import Path
p=Path(__file__).resolve().parents[1]/'frontend/src/main.tsx'
s=p.read_text(encoding='utf-8')
marker=" {!faculty&&session.current_question&&"
insert=''' {session.status==='faculty_review'&&<section className="panel"><h2>Faculty review needed</h2><p>{faculty?'Question generation stopped because no candidate passed the evidence and quality checks. Review the diagnostics and project extraction before resuming.':session.review_notice||'A well-supported question could not be prepared. Your saved work is available for faculty review.'}</p>{faculty&&<details><summary>Question-generation diagnostics (faculty only)</summary><pre>{JSON.stringify(session.generation_audit,null,2)}</pre></details>}</section>}
'''
s=s.replace(marker,insert+marker)
p.write_text(s,encoding='utf-8')
