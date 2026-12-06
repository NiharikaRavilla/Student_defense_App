"""One-time read-only source snapshot. Never copy secrets, runtime data, or Git metadata."""
from pathlib import Path
import shutil, hashlib, json
root=Path(__file__).resolve().parents[1]
source=root.parent/'Code'
if (root/'backend').exists():
    raise SystemExit('Source already copied; refusing to overwrite.')
ignore=shutil.ignore_patterns('__pycache__','tests','*.pyc')
shutil.copytree(source/'backend',root/'backend',ignore=ignore)
shutil.copytree(source/'migrations',root/'migrations',ignore=ignore)
shutil.copytree(source/'examples',root/'examples')
for name in ['requirements.txt','alembic.ini']:
    shutil.copy2(source/name,root/name)
(root/'frontend').mkdir(exist_ok=True)
for name in ['package.json','package-lock.json','tsconfig.json','vite.config.ts','vitest.config.ts','postcss.config.js','tailwind.config.js']:
    shutil.copy2(source/'frontend'/name,root/'frontend'/name)
(root/'docs').mkdir(exist_ok=True)
excluded={'.venv','node_modules','.git','__pycache__','.pytest_cache'}
files={}
for path in source.rglob('*'):
    rel=path.relative_to(source)
    if path.is_file() and not any(p in excluded for p in rel.parts) and path.suffix!='.log':
        files[str(rel)]=hashlib.sha256(path.read_bytes()).hexdigest()
(root/'docs/source-fingerprints.json').write_text(json.dumps(files,indent=2),encoding='utf-8')
print('Copied source only. Existing source/configuration/database fingerprints recorded:',len(files))
