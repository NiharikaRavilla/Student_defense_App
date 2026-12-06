from pathlib import Path
p=Path(__file__).resolve().parents[1]/'frontend/src/main.tsx'
s=p.read_text(encoding='utf-8')
s=s.replace("import {VoiceAnswer} from './VoiceAnswer';","import {VoiceAnswer} from './VoiceAnswer';\nimport {AuthPanel} from './AuthPanel';")
start=s.index(' if(!user)return ')
end=s.index(" const faculty=user.role==='instructor';",start)
s=s[:start]+" if(!user)return <AuthPanel onAuthenticated={async u=>{setUser(u);setSession(null);setProject(null);setAccepted(false);setConsent(false);window.history.replaceState(null,'','/');await refresh()}}/>;\n"+s[end:]
p.write_text(s,encoding='utf-8')
