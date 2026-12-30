#!/usr/bin/env bash
set -euo pipefail
umask 077
here=$(cd -- "$(dirname -- "$0")/.." && pwd)
exec /usr/bin/python3 -IB "$here/backend/wamith_worker/control.py" "$@"
