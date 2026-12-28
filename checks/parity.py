"""Exact matching. Only omit filesystem locations from the serialized page."""

import json
import sys
from pathlib import Path

import jsonschema
import wamith_engine
from wamith_engine.reader import Engine, digest

base = Path("/reference/ocr")
samples = Path("/samples")
out = Path("/results")
schema = json.loads(
    Path(wamith_engine.__file__).with_name("page.schema.json").read_text()
)
settings = json.loads((base / "settings.json").read_text())
reader = Engine()
assert settings["model_sha256"] == reader.pins and settings["truth_sha256"] == digest(
    samples / "truth.json"
)
report = []
for name in settings["order"]:
    before = json.loads((base / (name + ".json")).read_text())
    actual = reader.recognize(samples / name)
    for current, old in zip(actual, before["pages"], strict=True):
        rec = json.loads(
            json.dumps(current, default=lambda x: x.item(), allow_nan=False)
        )
        jsonschema.validate(rec, schema)
        geo = old["geometry"]
        if geo:
            geo.pop("image_path", None)
            if geo.get("source"):
                geo["source"].pop("pdf", None)
        equal = {
            k: rec[k] == old[k]
            for k in ["method", "text", "geometry", "scores", "page"]
        }
        equal["source"] = rec["source"]["sha256"] == before["sha256"]
        equal["order"] = (
            not geo or [l["source_index"] for l in rec["lines"]] == geo["order"]
        )
        if rec["method"] == "ocr":
            equal["reader"] = (
                rec["reader"]["sha256"] == settings["model_sha256"]["models/v1.onnx"]
            )
        if name == "scan.pdf" or (
            name in ("hybrid.pdf", "mixed.pdf") and rec["page"] == 2
        ):
            assert "و٢٤" in rec["text"]
        if name == "marks.png":
            assert "نُورُ" in rec["text"] and "نُورٌ" not in rec["text"]
        key = f"{name}-{rec['page']}"
        (out / (key + ".json")).write_text(
            json.dumps(rec, ensure_ascii=False, indent=2)
        )
        report.append(
            dict(
                case=key,
                match=equal,
                seconds=rec["seconds"],
                reference_seconds=before["seconds"],
                method=rec["method"],
                lines=len(rec["lines"]),
                scores=len(rec["scores"]),
                character_errors=old["metrics"]["char_errors"],
            )
        )
        print(key, equal, flush=True)
(out / "comparison.json").write_text(json.dumps(report, indent=2))
assert all(all(r["match"].values()) for r in report)
assert (
    reader.loads == 1 and not {"torch", "gradio", "web", "fastapi"} & sys.modules.keys()
)
