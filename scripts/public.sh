#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
unset PYTHONPATH PYTHONHOME
tmp=$(mktemp -d)
cache=()
if [[ -n ${WAMITH_WHEELS:-} ]]; then cache=(--no-index -f "$WAMITH_WHEELS"); fi
python3 -I -m venv "$tmp/build"
python3 -I -m venv "$tmp/test"
builder="$tmp/build/bin/python"
py="$tmp/test/bin/python"
"$builder" -I -m pip install "${cache[@]}" --require-hashes -r requirements/build.lock
"$builder" -I -m pip wheel --no-deps --no-build-isolation --no-index -w "$tmp" .
"$builder" -I scripts/audit.py "$tmp"/wamith-*.whl > "$tmp/audit.json"
"$py" -I -m pip install "${cache[@]}" --require-hashes -r requirements/engine.lock -r requirements/public-test.lock
"$py" -I -m pip install --no-deps --no-index "$tmp"/wamith-*.whl
"$py" -I -m pip check
"$py" -I -m pytest -q tests/test_alphabet_bidi.py tests/test_ocr_preprocess.py
cd "$tmp"
"$py" -I -m wamith_engine --help
printf '%s' 'الحروف العربية 123' > example.txt
"$py" -I -m wamith_engine recognize-page --input example.txt --out check
"$py" -I - <<'PY'
from pathlib import Path
import json
record = json.loads(Path("check/page.json").read_text())
assert record["reader"] is None and record["method"] == "native"
assert record["text"] == Path("example.txt").read_text() == Path("check/page.txt").read_text()
PY
