"""Read-only proof that original source, configuration, and database files remain unchanged."""
import hashlib,json
from pathlib import Path
root=Path(__file__).resolve().parents[1]
files=json.loads((root/'docs/source-fingerprints.json').read_text())
source=root.parent/'Code'
changed=[name for name,digest in files.items() if not (source/name).exists() or hashlib.sha256((source/name).read_bytes()).hexdigest()!=digest]
if changed:raise SystemExit('Original file changes detected: '+repr(changed))
print('PASS: all',len(files),'original file fingerprints unchanged, including original configuration and database.')
