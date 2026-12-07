"""Capture public model pricing evidence; never installs unverified tariffs."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import urlopen
import sys

url = 'https://api.avalai.ir/public/models'
target = Path(sys.argv[1])
if target.exists():
    raise SystemExit('Choose a new output; existing evidence is immutable.')
with urlopen(url, timeout=15) as response:
    raw = response.read()
models = json.loads(raw)['data']
selected = [{'id': m['id'], 'mode': m.get('mode'), 'pricing': m.get('pricing')}
            for m in models if m['id'] in {'claude-sonnet-5-5','text-embedding-3-small','cohere-rerank-v4.0-pro'}]
target.parent.mkdir(parents=True, exist_ok=True)
target.write_text(json.dumps({'source':url,'fetched_at':datetime.now(timezone.utc).isoformat(),
    'response_sha256':hashlib.sha256(raw).hexdigest(),'models':selected,
    'installed':False,'limits':'Public pricing snapshot. Account currency, UNIT conversion, cache creation and rerank billing units require verification before enforcement.'},ensure_ascii=False,indent=2),encoding='utf-8')
print(str(target))
