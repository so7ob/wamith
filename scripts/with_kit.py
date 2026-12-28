"""Prepare a private validation copy without modifying the checkout or overwriting files."""
import argparse
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("kit", type=Path)
parser.add_argument("destination", type=Path)
args = parser.parse_args()
kit = args.kit.resolve()
dst = args.destination.resolve()
src = Path(__file__).resolve().parents[1]
if dst.is_relative_to(src) or dst.is_relative_to(kit) or dst.exists():
    parser.error("Choose a new private path outside the checkout and the kit")
dst.mkdir(mode=0o700)
for name in subprocess.check_output(["git","ls-files","-z"],cwd=src).decode().split("\0"):
    if not name:
        continue
    p = src/name
    if p.is_symlink() or not p.is_file():
        raise ValueError("unexpected repository entry")
    (dst/name).parent.mkdir(exist_ok=True,parents=True)
    shutil.copy2(p,dst/name)
for name, sha in json.loads((kit/"manifest.json").read_text()).items():
    p = kit/name
    target = dst/name
    if (target.exists() or not target.resolve().is_relative_to(dst) or p.is_symlink()
            or not p.resolve().is_relative_to(kit) or hashlib.sha256(p.read_bytes()).hexdigest()!=sha):
        raise ValueError("invalid private kit entry")
    target.parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(p,target)
