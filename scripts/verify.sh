#!/usr/bin/env bash
# No checkout, cloud, network or mutable global environment involved.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
unset PYTHONPATH PYTHONHOME
out=$(realpath -m "${1:?new private output directory required}")
: "${WAMITH_RESOURCES:?path to private verification kit}" "${WAMITH_WHEELS:?local wheels}"
[[ "$out" != "$PWD" && "$out" != "$PWD/"* ]] || exit 2
mkdir "$out"
trap 'echo "$?" > "$out/exit"' EXIT
scripts/build.sh "$out/build" > "$out/build.log" 2>&1
wheel=("$out"/build/wamith-*.whl)
install_env() {
  scripts/install.sh "$1" "$out/$1-env" "${wheel[0]}" > "$out/$1-install.log" 2>&1
}
run_suite() {
  scripts/suite.sh "$1" "$out/$2-env" "$out/$1"
}
install_env lab
# Fail immediately if the studio regresses. Never rely on automatic discovery.
run_suite web lab
run_suite tests lab &
engine_pid=$!
run_suite browser lab &
browser_pid=$!
run_suite ml lab &
ml_pid=$!
run_suite lab lab &
data_pid=$!
run_suite compat lab &
compat_pid=$!
(install_env tables && run_suite tables tables) &
tables_pid=$!
(install_env engine && run_suite contract engine && run_suite parity engine) &
read_pid=$!
(install_env studio && run_suite live studio) &
live_pid=$!
rc=0
for child in "$engine_pid" "$browser_pid" "$ml_pid" "$data_pid" "$compat_pid" "$tables_pid" "$read_pid" "$live_pid"; do
  wait "$child" || rc=1
done
python3 -I scripts/results.py "$out" "$WAMITH_RESOURCES/reference" || rc=1
exit "$rc"
