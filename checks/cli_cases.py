"""Run with both the unmodified R00 code and the installed CLI."""

import json
import os
import subprocess
import sys
from pathlib import Path
from PIL import Image


def run():
    baseline = Path("/origin").exists()
    output = Path("/results")
    crop = output / "line.png"
    Image.open("/samples/arabic.png").crop((400, 250, 1540, 385)).save(crop)
    command = [sys.executable, "-m", "waraqa.cli"] if baseline else ["/venv/bin/waraqa"]
    env = dict(os.environ)
    if baseline:
        env["PYTHONPATH"] = "/origin/src"
    settings = ["--model-dir", "/models/waraqa"]
    result = {}
    for cfg in [[], ["--no-split"], ["--no-crop"], ["--no-split", "--no-crop"]]:
        s = subprocess.check_output(
            command + [str(crop), *settings, *cfg], text=True, env=env
        )
        assert s.strip()
        result[str(cfg)] = s
    for key, source, opts in [
        ("range", "hybrid.pdf", ["--pages", "2-2", "--page-breaks"]),
        ("english", "arabic.png", ["--page"]),
        ("arabic", "arabic.png", ["--page", "--no-english"]),
    ]:
        dest = output / key
        subprocess.run(
            command
            + [
                "/samples/" + source,
                *opts,
                *settings,
                "--confidence",
                "--out",
                str(dest),
            ],
            env=env,
            check=True,
        )
        scores = list((output / (key + ".confidence")).glob("*.json"))
        assert len(scores) == 1
        records = json.loads(scores[0].read_text())
        assert records and all(0 <= r["score"] <= 1 for r in records)
        data = json.loads(next((dest / "pages").glob("*.json")).read_text())
        if key == "range":
            assert data["source"]["index"] == 1
        result[key] = {
            "text": (dest / "book.txt").read_text(),
            "confidence": records,
            "lines": data["lines"],
            "order": data["order"],
        }
    (output / "cli.json").write_text(json.dumps(result, indent=2, ensure_ascii=False))
    if not baseline:
        assert result == json.loads(Path("/reference/cli.json").read_text())
    return result


if __name__ == "__main__":
    run()
