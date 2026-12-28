"""Run the original browser journey with its original assertions and capture both viewports."""

import json
import subprocess as sp
import sys
from pathlib import Path

out = Path("/results")
job = [sys.executable, "-I", "-m", "wamith_engine.service"]
browser = next(Path("/browser").rglob("chrome-headless-shell"), None) or next(
    Path("/browser").rglob("headless_shell")
)
sp.run(job + ["start", "ui"], check=True)
try:
    sp.run(
        [
            sys.executable,
            "/browser_check.py",
            "--edge",
            str(browser),
            "--screenshots",
            str(out),
        ],
        check=True,
    )
finally:
    sp.run(job + ["stop", "ui"], check=True)
from PIL import Image

views = {}
for key in ["editor", "mobile"]:
    with Image.open(out / f"browser-smoke-{key}.png") as img:
        views[key] = list(img.size)
assert views == {"editor": [1440, 950], "mobile": [430, 860]}
(out / "views.json").write_text(json.dumps(views))
