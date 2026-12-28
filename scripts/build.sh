#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
: "${WAMITH_WHEELS:?Set WAMITH_WHEELS to the offline wheel directory}"
out=$(realpath -m "${1:?New private build directory}")
umask 077
unset PYTHONPATH PYTHONHOME
mkdir "$out"
python3 -I -m venv "$out/builder"
py="$out/builder/bin/python"
export PIP_CONFIG_FILE=/dev/null PIP_DISABLE_PIP_VERSION_CHECK=1
"$py" -I -m pip install --no-index -f "$WAMITH_WHEELS" --require-hashes -r requirements/build.lock
# Build in a fresh staging tree, with no state or previous build products.
mkdir "$out/stage"
cp pyproject.toml setup.py README.md LICENSE NOTICE "$out/stage"
cp --parents src/waraqa/*.py src/waraqa/book/*.py src/wamith_engine/*.{py,json} \
  web/*.py web/{api,core,ui}/*.py web/assets/*.js train/*.py data/*.py \
  eval/{__init__,benchmark}.py "$out/stage"
if [[ -f data/benchmark_exclusions.bin.gz ]]; then
  cp --parents data/benchmark_exclusions.bin.gz "$out/stage"
fi
"$py" -I -m pip wheel --no-index --no-build-isolation --no-deps --wheel-dir "$out" "$out/stage"
"$py" -I scripts/audit.py "$out"/wamith-*.whl > "$out/contents.json"
