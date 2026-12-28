#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
: "${WAMITH_WHEELS:?Set WAMITH_WHEELS}"
umask 077
unset PYTHONPATH PYTHONHOME
profile=${1:?engine, studio, lab or tables}
case "$profile" in engine|studio|lab|tables) ;; *) exit 2 ;; esac
envdir=$(realpath -m "${2:?New environment path}")
wheel=$(realpath "${3:?Wamith wheel}")
mkdir "$envdir"
python3 -I -m venv "$envdir"
py="$envdir/bin/python"
links=(-f "$WAMITH_WHEELS")
if [[ $profile == tables ]]; then links+=(-f "$WAMITH_WHEELS/../table-wheels"); fi
export PIP_CONFIG_FILE=/dev/null PIP_DISABLE_PIP_VERSION_CHECK=1
"$py" -I -m pip install --no-index "${links[@]}" --require-hashes --no-compile -r "requirements/$profile.lock"
"$py" -I -m pip install --no-index --no-deps --no-compile "$wheel"
"$py" -I -m pip check
