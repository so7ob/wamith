"""Six resident-model checks from the archived R00 four-line probe."""

import json
import time
import subprocess
import sys
from pathlib import Path

import onnx
from PIL import Image
from safetensors import safe_open
from wamith_engine.reader import digest
from waraqa import Waraqa
from web.core.model_catalog import inspect_model
from web.api.evaluate import clean
from web.core.training import validate_dimensions

out = Path("/results")
expected = json.loads(Path("/reference/ml/models.json").read_text())
labels = json.loads(Path("/samples/truth.json").read_text())["arabic.png"][0]["lines"]
image = Image.open("/samples/arabic.png")
batch = []
lines = out / "lines"
lines.mkdir()
with (lines / "labels.tsv").open("w") as f:
    for i, label in enumerate(labels):
        crop = image.crop((400, 115 + i * 135, 1540, 250 + i * 135))
        crop.save(lines / f"{i}.png")
        batch.append(crop)
        print(f"{i}.png", label, sep="\t", file=f)
results = {}
for key, ref in expected.items():
    model = Path("/") / key
    assert digest(model) == ref["sha256"] and ref["passed"]
    typed = inspect_model(model)
    data = dict(sha256=digest(model), type=typed[0] if typed else "auxiliary")
    assert data["type"] == ref["type"]
    if model.suffix == ".safetensors":
        with safe_open(model, framework="np") as archive:
            data.update(tensors=len(archive.keys()), dimensions=list(typed[1]))
        validate_dimensions(str(model), typed[1][0], typed[1][1], typed[1][3])
        assert (
            data["tensors"] == ref["tensors"]
            and data["dimensions"] == ref["dimensions"]
        )
    else:
        onnx.checker.check_model(str(model))
        data["graph_checked"] = True
        if typed:
            reader = Waraqa(model, threads=2)
            start = time.monotonic()
            reads = reader.recognize(batch, split=False)
            data.update(
                seconds=time.monotonic() - start,
                version=reader.version,
                count=len(reads),
                exact=sum(
                    clean(t) == clean(o.text)
                    for t, o in zip(labels, reads, strict=True)
                ),
                texts=[o.text for o in reads],
                confidences=[o.confidence for o in reads],
            )
            for k in ("count", "version", "exact", "confidences"):
                assert ref[k] == data[k], (key, k)
    assert digest(model) == ref["sha256"]
    results[key] = data
    print(key, data.get("exact"), flush=True)
(out / "models.json").write_text(json.dumps(results, ensure_ascii=False, indent=2))
subprocess.run(
    [
        sys.executable,
        "-m",
        "eval.benchmark",
        "lines",
        "--model",
        "/models/waraqa/models/v1.onnx",
        "--data",
        str(lines),
        "--json-out",
        str(out / "evaluation.json"),
    ],
    check=True,
)
metrics = json.loads((out / "evaluation.json").read_text())
assert metrics["n_lines"] == len(labels) and metrics["exact_match"] == 1.0
from train.reader import load_warm_start

for key, data in results.items():
    if not key.endswith(".safetensors"):
        continue
    p = Path("/") / key
    with safe_open(p, framework="np") as handle:
        alphabet = json.loads(handle.metadata()["alphabet"])
    d, heads, layers, height, _ = data["dimensions"]
    model, stats = load_warm_start(
        str(p), alphabet, height, d=d, layers=layers, heads=heads
    )
    assert stats["copied_exact"] == len(alphabet) and digest(p) == data["sha256"]
    data["warm_start"] = stats
(out / "models.json").write_text(json.dumps(results, ensure_ascii=False, indent=2))
