from pathlib import Path
p=Path(__file__).resolve().parents[1]/'frontend/src/main.tsx'
s=p.read_text(encoding='utf-8')
s=s.replace(" async function refresh(){", " const [selectedReport,setSelectedReport]=useState<{projectId:string;name:string;status:'uploading'|'ready'|'failed'}|null>(null);\n async function refresh(){",1)
start=s.index('<label className="upload">Upload project report')
end=s.index('</label>',start)+len('</label>')
s=s[:start]+'''<label className="upload"><span>Choose project report</span><input className="sr-only" aria-label="Upload project report" disabled={busy} type="file" accept=".pdf,.md,.txt,.py,.js,.ts,.json" onChange={e=>{
 const f=e.target.files?.[0];if(!f)return;
 const projectId=project.id;setSelectedReport({projectId,name:f.name,status:'uploading'});
 void task(async()=>{try{
  const data=new FormData();data.append('file',f);await api(`/projects/${projectId}/artifacts`,{method:'POST',body:data});
  setProject(await api(`/projects/${projectId}`));await refresh();
  setSelectedReport({projectId,name:f.name,status:'ready'});setNotice('Report extracted and indexed. Ready for defense.');
 }catch(error){setSelectedReport({projectId,name:f.name,status:'failed'});throw error}});
 e.target.value='';
 }}/></label>{selectedReport?.projectId===project.id?<p role="status" className="artifact">Selected file: <strong>{selectedReport.name}</strong> <span className="badge">{selectedReport.status==='uploading'?'Uploading & processing…':selectedReport.status==='ready'?'Uploaded · Ready for defense':'Upload failed · choose again'}</span></p>:<p className="muted">No file selected.</p>}'''+s[end:]
p.write_text(s,encoding='utf-8')
p=Path(__file__).resolve().parents[1]/'frontend/src/style.css'
s=p.read_text(encoding='utf-8')
rule='\n.upload:focus-within{outline:3px solid #64894b;outline-offset:3px}\n'
if rule.strip() not in s:s+=rule
p.write_text(s,encoding='utf-8')
