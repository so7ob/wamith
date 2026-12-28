"""Number and publish local model releases together with their provenance."""

import hashlib
import json
import logging
import re
from pathlib import Path

from web import config

from .book_manager import read_json, write_json
from .history import database, private_dir, timestamp
from .model_catalog import inspect_model, relative_name


def release_root():
    return config.TRAINED_MODELS_DIR


def _family(source, requested, mode):
    name = (requested or "").strip()
    if not name:
        if not source:
            raise ValueError("اختر النموذج الأصلي أولاً.")
        name = "reader" if source == "scratch" else Path(source).stem
        name = re.sub(r"-r[0-9]{3,}$", "", name).removesuffix("-fp32")
        if mode:
            name += "-" + mode
    name = re.sub(r"(?i)\.(onnx|safetensors)$", "", name)
    if not re.fullmatch(r"[\w\u064b-\u065f][\w\u064b-\u065f .-]{0,79}", name) or name.endswith((".", " ")):
        raise ValueError(
            "أدخل اسماً فقط حتى 80 حرفاً، دون مسار أو امتداد. يمكن استخدام الحروف والأرقام والمسافات والشرطة."
        )
    return name


def next_release(source, requested="", mode=None):
    family = _family(source, requested, mode)
    root = release_root()
    latest = 0
    if (private_dir() / "studio.sqlite3").exists():
        with database() as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='model_releases'").fetchone():
                latest = db.execute(
                    "SELECT coalesce(max(serial),0) FROM model_releases WHERE family=?", (family,)
                ).fetchone()[0]
    pattern = re.compile(re.escape(family) + r"-r([0-9]{3,})", re.I)
    if root.is_dir():
        for path in root.iterdir():
            match = pattern.fullmatch(path.name)
            if match:
                latest = max(latest, int(match[1]))
    name = f"{family}-r{latest + 1:03d}"
    return root / name / f"{name}.onnx"


def output_preview(source, requested="", mode=None):
    try:
        return relative_name(next_release(source, requested, mode))
    except ValueError as exc:
        return f"⚠ {exc}"


def _artifact(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return {"path": relative_name(path), "bytes": path.stat().st_size, "sha256": digest.hexdigest()}


def _store(record):
    with database() as db:
        db.execute(
            """INSERT INTO model_releases(name,family,serial,saved,operation,parent,manifest)
            VALUES(?,?,?,?,?,?,?) ON CONFLICT(name) DO NOTHING""",
            (
                record["name"],
                record["family"],
                record["serial"],
                record["saved"],
                record["operation"],
                record["parent"],
                json.dumps(record, ensure_ascii=False),
            ),
        )


def sync_releases():
    """Recover published manifests after a restart or a database restore."""
    release_root().mkdir(exist_ok=True, parents=True)
    for path in release_root().glob("*/release.json"):
        try:
            record = read_json(path)
            if record["name"] != path.parent.name or record["mode"] not in ("training", "fp16w", "int8"):
                continue
            if not record["source"]["path"] or not record["files"][0]["sha256"]:
                continue
            _store(record)
            marker = path.parent / ".building"
            if marker.exists():
                marker.unlink(missing_ok=True)
        except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
            logging.warning("Skipping invalid model release %s: %s", path, exc)


def release_history():
    with database() as db:
        return [json.loads(row[0]) for row in db.execute("SELECT manifest FROM model_releases ORDER BY saved DESC")]


def begin_release(job, command, mode=None):
    """Allocate a unique directory only when an operation actually starts."""
    dst = Path(command[command.index("--out") + 1])
    if dst.parent.parent != release_root() or dst.stem != dst.parent.name:
        raise ValueError("مسار الإصدار غير صالح.")
    source = command[command.index("--src" if mode else "--base") + 1]
    family, serial = dst.stem.rsplit("-r", 1)
    if source == "scratch":
        original = {"path": "scratch"}
    elif source == "v9":
        original = {"path": command[command.index("--repo") + 1] + "/pytorch/v9.safetensors"}
    else:
        original = _artifact(Path(source))
    parent = None
    for record in release_history():
        if any(
            item["sha256"] == original.get("sha256")
            and config.project_path(item["path"]) == config.project_path(original["path"])
            for item in record["files"]
        ):
            parent = record
            break
    if mode not in (None, "fp16w", "int8"):
        raise ValueError("طريقة تكميم غير صالحة.")
    dst.parent.mkdir(parents=True, exist_ok=False)
    (dst.parent / ".building").touch()
    job.record.output = dst
    job.append(f"\nالإصدار {dst.stem} ← {original['path']}\n")
    return {
        "name": dst.stem,
        "family": family,
        "serial": int(serial),
        "operation": job.record.id,
        "mode": mode or "training",
        "source": original,
        "origin": parent.get("origin", parent["source"]) if parent else original,
        "parent": parent["name"] if parent else None,
        "lineage": [*parent["lineage"], parent["name"]] if parent else [],
        "command": command,
        "training": parent["training"] if mode and parent else None,
    }


def publish_release(job, record):
    if job.stopped:
        raise InterruptedError("أوقفت العملية قبل تسجيل الإصدار.")
    dst = Path(job.record.output)
    expected = {"training": "FP32", "fp16w": "FP16", "int8": "INT8"}[record["mode"]]
    info = inspect_model(dst)
    if not info or info[0] != expected:
        raise ValueError("لم ينتج ملف ONNX بالصيغة المطلوبة، ولم يُنشر الإصدار.")
    record["files"] = [_artifact(dst)]
    if record["mode"] == "training":
        weights = dst.with_suffix(".safetensors")
        if not inspect_model(weights):
            raise ValueError("تعذّر التحقق من أوزان التدريب.")
        record["files"].append(_artifact(weights))
        record["training"] = read_json(dst.parent / "training.json")
    record["saved"] = timestamp()
    write_json(dst.parent / "release.json", record)
    _store(record)
    (dst.parent / ".building").unlink()
    return job.append(f"\nتم تسجيل الإصدار {dst.stem} في {dst.parent}\n")
