import base64
import hashlib
import json
from pathlib import Path


def encode(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def compute(job, path, engines):
    payload = job["payload"]
    kind = job["kind"]
    out = dict(kind=kind, number=job["number"])
    if kind == "read":
        from wamith_engine import Engine

        spec = job["settings"]
        key = (spec["model_version"], spec["model_digest"])
        if key not in engines:
            engines.clear()
            engines[key] = Engine()
        engine = engines[key]
        raw = base64.b64decode(payload["image"], validate=True)
        if digest(raw) != payload["digest"] or engine.pins["models/v1.onnx"] != key[1]:
            raise ValueError()
        raster = path / "page.png"
        raster.write_bytes(raw)
        out["page"] = engine.recognize_page(
            raster, model=key[0], profile=spec["profile"], mode="ocr"
        )
    elif kind == "export":
        out["text"] = "\n\f\n".join(p["text"] for p in payload["pages"])
    elif kind == "integration":
        out.update(
            contract="wamith.integration/1",
            pages=payload["pages"],
            journey=job["journey"],
        )
    elif kind == "training":
        # A bounded calibration step to exercise checkpoint transport without altering OCR weights.
        w = payload["checkpoint"]
        examples = [(0.2, 0.1), (0.4, 0.3), (0.75, 0.6), (0.9, 0.8)]
        gradient = sum((w * x - y) * x for x, y in examples) / len(examples)
        out.update(
            step=payload["step"],
            checkpoint=w - 0.2 * gradient,
            adapter="linear-calibration/1",
        )
    else:
        raise ValueError()
    return out


def child(pipe):
    engines = {}
    while True:
        try:
            job, folder = pipe.recv()
        except EOFError:
            return
        try:
            path = Path(folder)
            output = encode(compute(job, path, engines))
            (path / "output").write_bytes(output)
            pipe.send((digest(output), sum(x.loads for x in engines.values())))
        except Exception:
            pipe.send((None, 0))
