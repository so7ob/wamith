#!/usr/bin/env bash
# Run only the selected wheel, fixtures and checks. Tests opt in to a read-only source view.
set -euo pipefail
umask 077
project=$(cd "$(dirname "$0")/.." && pwd)
: "${WAMITH_RESOURCES:?Missing private test kit}"
r=$(realpath "$WAMITH_RESOURCES")
envdir=$(realpath "$1")
out=$(realpath -m "$2")
shift 2
mkdir -p "$out"/{state,work}
box=(--unshare-all --die-with-parent --new-session --clearenv
 --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/sbin /sbin --symlink usr/lib /lib --symlink usr/lib64 /lib64
 --proc /proc --dev /dev --tmpfs /dev/shm --tmpfs /tmp --dir /tmp/home
 --ro-bind /sys/devices/system/cpu /sys/devices/system/cpu
 --ro-bind /etc/ld.so.cache /etc/ld.so.cache --ro-bind /etc/fonts /etc/fonts --ro-bind /etc/hosts /etc/hosts
 --ro-bind /etc/passwd /etc/passwd --ro-bind /etc/group /etc/group --ro-bind /etc/nsswitch.conf /etc/nsswitch.conf
 --ro-bind /etc/ssl/certs /etc/ssl/certs --ro-bind /usr/lib/os-release /etc/os-release
 --ro-bind "$envdir" /venv --symlink /venv "$envdir" --bind "$out" /results --ro-bind "$project/checks" /checks
 --ro-bind "$r/models" /models --ro-bind "$r/samples" /samples --ro-bind "$r/reference" /reference
 --ro-bind "$r/data/fonts" /results/state/data/fonts
 --setenv PATH /venv/bin:/usr/bin:/usr/sbin --setenv HOME /tmp/home --setenv LANG C.UTF-8
 --setenv WAMITH_MODELS /models --setenv WAMITH_HOME /results/state --setenv PYTHONDONTWRITEBYTECODE 1
 --setenv WAMITH_API_PORT 18762 --setenv WAMITH_UI_PORT 7861
 --setenv GRADIO_ANALYTICS_ENABLED False --setenv DO_NOT_TRACK 1 --setenv PIP_NO_INDEX 1
 --setenv TRANSFORMERS_OFFLINE 1 --setenv HF_HUB_OFFLINE 1 --setenv HF_HUB_DISABLE_TELEMETRY 1
 --setenv NO_PROXY '*' --setenv OMP_NUM_THREADS 2 --setenv OPENBLAS_NUM_THREADS 1
 --setenv MKL_NUM_THREADS 2 --setenv TZ UTC)
cwd=/results/work
case "${WAMITH_SUITE:-}" in
 tests|web|tables)
   for name in data/*.py data/benchmark_exclusions.bin.gz eval tests train web pyproject.toml BENCHMARKS.md CONTAMINATION.md README.md;do
      box+=(--ro-bind "$project/$name" "/repo/$name")
   done
   box+=(--ro-bind "$r/data/fonts" /repo/data/fonts --ro-bind "$r/models" /repo/models
     --ro-bind "$r/fixtures" /tmp/home/.cache --setenv HF_HUB_CACHE /tmp/home/.cache/huggingface/hub)
   cwd=/repo;;
 browser) box+=(--ro-bind "$r/browser" /browser --ro-bind "$project/web/browser_v2_check.py" /browser_check.py);;
 ml) box+=(--ro-bind "$r/experiment.onnx" /experiment.onnx);;
esac
exec bwrap "${box[@]}" --chdir "$cwd" "$@"
