#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export WAMITH_SUITE="$1"
envdir=$2
out=$3
mkdir -p "$out"
case "$1" in
 tests|web)
 args=(python -B -m pytest -p no:cacheprovider "$1" -q -ra --tb=short --junitxml=/results/results.xml);;
 tables)
 args=(bash -ec 'python -m eval.tables generate /results/cases --font data/fonts/Amiri-Regular.ttf
 python -m eval.tables score /results/cases --models /models/waraqa --out /results/report.json');;
 browser|ml|parity|live|contract|compat|lab)
 args=(python -B "/checks/$1.py");;
 *) exit 2;;
esac
status=0
scripts/isolate.sh "$envdir" "$out" "${args[@]}" >"$out/output.log" 2>&1 || status=$?
echo "$status" > "$out/exit"
tail -5 "$out/output.log" | cut -c1-170
exit "$status"
