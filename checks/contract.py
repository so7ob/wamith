"""Installed-package tests in a minimal environment, without the checkout."""

import concurrent.futures
import importlib.util
import json
import os
import socket
import subprocess
import sys
from pathlib import Path

import jsonschema
from PIL import Image
import wamith_engine
import waraqa
from wamith_engine.reader import Engine
from data.corpus_text import read_corpus

out = Path("/results")
sample = Path("/samples/arabic.png")
ref = json.loads(Path("/reference/ocr/arabic.png.json").read_text())["pages"][0]
schema = json.loads(
    Path(wamith_engine.__file__).with_name("page.schema.json").read_text()
)
jsonschema.Draft202012Validator.check_schema(schema)
assert "PYTHONPATH" not in os.environ and not Path("/repo").exists()
assert all(not Path(s).exists() for s in ("/origin", "/vault", "/checkout"))
assert socket.if_nameindex() == [(1, "lo")] and not subprocess.check_output(
    ["ip", "route"]
)
assert all(
    importlib.util.find_spec(k) is None
    for k in ["gradio", "fastapi", "torch", "transformers"]
)
origins = {
    k: importlib.util.find_spec(k).origin
    for k in ["wamith_engine", "waraqa", "data", "pymupdf", "onnxruntime"]
}
assert all(p.startswith("/venv/") for p in origins.values())
(out / "origins.json").write_text(
    json.dumps(
        dict(modules=origins, python=sys.executable, path=sys.path, cwd=os.getcwd()),
        indent=2,
    )
)
(out / "small.txt").write_text("سلام على القارئ\n")
read_corpus(out / "small.txt", check_only=True)
cmd = [sys.executable, "-I", "-m", "wamith_engine"]
assert "recognize-page" in subprocess.check_output(cmd + ["--help"], text=True)
checks = {}


def run(name, src=sample, *, ok=False, env=None, folder=None, args=()):
    dest = folder or out / name
    p = subprocess.run(
        cmd + ["recognize-page", "--input", str(src), "--out", str(dest), *args],
        env={**os.environ, **(env or {})},
        capture_output=True,
        text=True,
        timeout=120,
    )
    checks[name] = p.returncode
    assert (p.returncode == 0) == ok, (name, p.stderr)
    assert not any(
        s in p.stderr + p.stdout for s in ["/results", "/samples", "/venv", "المبيعات"]
    )
    if not ok:
        assert p.stderr.strip() and (folder or not (dest / "page.json").exists())
        return
    r = json.loads((dest / "page.json").read_text())
    jsonschema.validate(r, schema)
    assert r["text"] == (dest / "page.txt").read_text() == ref["text"]
    assert (
        r["scores"] == ref["scores"]
        and r["geometry"]["order"] == ref["geometry"]["order"]
    )
    assert len(r["lines"]) == len(ref["geometry"]["order"])
    assert all(l["confidence"] is not None for l in r["lines"])
    assert Image.open(dest / "regions.png").size == (
        r["coordinates"]["width"],
        r["coordinates"]["height"],
    )
    return r


with concurrent.futures.ThreadPoolExecutor(2) as pool:
    a, b = list(pool.map(lambda key: run(key, ok=True), ["first", "second"]))
assert {k: v for k, v in a.items() if k != "seconds"} == {
    k: v for k, v in b.items() if k != "seconds"
}
original = (out / "first/page.json").read_bytes()
run("occupied", folder=out / "first")
assert (out / "first/page.json").read_bytes() == original
run("unknown", args=["--model", "unlisted"])
run("missing", env={"WAMITH_MODELS": "/unavailable"})
f = out / "invalid/waraqa/models/v1.onnx"
f.parent.mkdir(parents=True)
f.write_bytes(b"no-model")
(f.parent.parent / "book").symlink_to("/models/waraqa/book")
run("invalid-weight", env={"WAMITH_MODELS": str(out / "invalid")})
(out / "bad.png").write_bytes(b"\x89PNGfake")
run("corrupt", out / "bad.png")
run("unwritable", folder=Path("/samples/forbidden"))
run("bad-page", args=["--page", "0"])
# Actual image transformations, including EXIF orientation and PDF crop/rotation.
from wamith_engine.reader import preview
import pymupdf

rotated = out / "rotated.png"
im = Image.open(sample)
exif = im.getexif()
exif[274] = 6
im.transpose(Image.Transpose.ROTATE_90).save(rotated, exif=exif)
reader = Engine()
r = reader.recognize_page(rotated)
assert r["geometry"] == a["geometry"] and r["scores"] == a["scores"]
assert preview(rotated, r).tobytes() == im.convert("RGB").tobytes()
pdf = out / "crop.pdf"
with pymupdf.open() as d:
    pg = d.new_page(width=450, height=610)
    pg.insert_text((130, 180), "Mixed 123")
    pg.set_cropbox(pymupdf.Rect(30, 40, 420, 500))
    pg.set_rotation(90)
    d.save(pdf)
result = reader.recognize_page(pdf, mode="native")
frame = preview(pdf, result)
assert result["method"] == "native" and result["reader"] is None
assert result["coordinates"]["transform"]["pdf_rotation_cw"] == 90
assert "Mixed 123" in result["text"]
for l in result["lines"]:
    assert (
        l["confidence"] is None
        and frame.crop(l["box"]).convert("L").getextrema()[0] < 128
    )
checks.update(exif=0, crop_pdf=0, corpus_without_torch=0)
(out / "cases.json").write_text(json.dumps(checks, indent=2))
print("PASS", len(checks), "cases")
