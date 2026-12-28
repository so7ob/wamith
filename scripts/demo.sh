#!/usr/bin/env bash
set -euo pipefail
umask 077
: "${WAMITH_MODELS:?Specify the directory containing waraqa}"
dir=${WAMITH_EXAMPLES:?Specify your local comparison sample directory}
python=${WAMITH_PYTHON:-python}
out=${1:-$(mktemp -d "${TMPDIR:-/tmp}/wamith-XXXXXXXX")/page}
"$python" -I -m wamith_engine recognize-page --input "$dir/arabic.png" --model baseline --out "$out"
"$python" -I - "$dir" "$out" <<'PY'
import json,sys
from pathlib import Path
old,new=map(Path,sys.argv[1:])
a,b=[json.loads((folder/'page.json').read_text()) for folder in (old,new)]
assert (new/'page.txt').read_text()==b['text']==(old/'page.txt').read_text()
for k in ('source','method','scores','geometry','lines','regions','coordinates'):
    assert a[k]==b[k], k
assert a['reader']['resources']==b['reader']['resources']
print(b['text'])
for item in b['lines']:
    print(item['sequence'],item['box'],item['confidence'])
print('مطابق للمرجع المحلي',new/'regions.png')
PY
