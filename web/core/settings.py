"""Studio preferences and local snapshots."""

import json
import shutil
import sqlite3
import tempfile
from datetime import datetime
from pathlib import Path

from web import config

from .book_manager import read_json, write_json
from .history import private_dir

DEFAULTS = {"autosave": True, "workers": min(4, config.MAX_WORKERS), "model": "v1", "theme": "light"}


def preferences():
    path = private_dir() / "preferences.json"
    return {**DEFAULTS, **(read_json(path) if path.is_file() else {})}


def save_preferences(autosave, workers, model, theme):
    if theme not in ("light", "dark"):
        raise ValueError("اختر المظهر النهاري أو الليلي.")
    if model not in config.STANDARD_MODELS:
        from .model_catalog import inspect_model

        path = config.model_file(model)
        if not inspect_model(path):
            raise ValueError("اختر نموذج قارئ متوافقاً.")
    value = {
        "autosave": bool(autosave),
        "workers": max(1, min(int(workers), config.MAX_WORKERS)),
        "model": model,
        "theme": theme,
    }
    write_json(private_dir() / "preferences.json", value)
    return "حُفظت التفضيلات."


def reset_preferences():
    write_json(private_dir() / "preferences.json", DEFAULTS)
    return (*DEFAULTS.values(), "استُعيدت الإعدادات الافتراضية.")


def diagnostics():
    import importlib.metadata
    import platform
    import subprocess

    import onnxruntime as ort

    result = (
        f"Python {platform.python_version()} · Gradio {importlib.metadata.version('gradio')}\n"
        f"ONNX Runtime {ort.__version__}\nProviders: {', '.join(ort.get_available_providers())}\n"
    )
    result += f"PyTorch {importlib.metadata.version('torch')}\nمسار البيانات {config.OUTPUT_DIR}\n"
    try:
        probe = subprocess.run(
            [
                config.PYTHON,
                "-c",
                "import torch; print('CUDA:',torch.version.cuda,'available:',torch.cuda.is_available()); "
                "print(torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'CPU')",
            ],
            capture_output=True,
            text=True,
            timeout=20,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        result += probe.stdout
    except (OSError, subprocess.TimeoutExpired):
        result += "لم ينته فحص PyTorch."
    try:
        proc = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,driver_version,memory.total,memory.used,utilization.gpu",
                "--format=csv,noheader",
            ],
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        result += proc.stdout or "لم تتوفر بيانات nvidia-smi."
    except (OSError, subprocess.TimeoutExpired):
        result += "لم تتوفر بيانات GPU."
    return result


def backup():
    from .runner import ProcessManager

    with ProcessManager("نسخة احتياطية") as job:
        dest = Path(tempfile.mkdtemp(prefix="backup-", dir=config.STUDIO_HOME))
        job.record.output = dest
        shutil.copytree(config.OUTPUT_DIR, dest / "studio", ignore=shutil.ignore_patterns("studio.sqlite3*"))
        with (
            sqlite3.connect(private_dir() / "studio.sqlite3") as source,
            sqlite3.connect(dest / "studio/history/private/studio.sqlite3") as target,
        ):
            source.backup(target)
            if target.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("فشل التحقق من قاعدة النسخة.")
        if config.MODELS_DIR.exists():
            shutil.copytree(config.MODELS_DIR, dest / "models")
        if config.DATA_DIR.exists():
            shutil.copytree(config.DATA_DIR, dest / "data", ignore=shutil.ignore_patterns("__pycache__"))
        write_json(dest / "backup.json", {"created": datetime.now().isoformat(), "source": str(config.STUDIO_HOME)})
        return f"تم حفظ النسخة والتحقق من SQLite: {dest}"


def restore_backup(value):
    """Restore to a new isolated home. Never overwrite the current studio."""
    source = Path(value).resolve()
    if not source.is_dir() or not (source / "backup.json").is_file():
        raise ValueError("اختر مجلداً يحتوي backup.json.")
    old = read_json(source / "backup.json")["source"]
    old_output = Path(old) / ("studio" if Path(old) != config.ROOT_DIR else "runs/studio")
    target = Path(tempfile.mkdtemp(prefix="restored-", dir=config.STUDIO_HOME))
    for name in ("studio", "models", "data"):
        if (source / name).is_dir():
            shutil.copytree(source / name, target / name)

    roots = [
        (old_output, target / "studio"),
        (Path(old) / "models", target / "models"),
        (Path(old) / "data", target / "data"),
    ]

    def rebase(value):
        if isinstance(value, dict):
            updated = {k: rebase(v) for k, v in value.items()}
            if "sha256" in value and updated.get("path") != value.get("path"):
                updated.setdefault("archived_path", value["path"])
            return updated
        if isinstance(value, list):
            return [rebase(v) for v in value]
        if isinstance(value, str):
            path = Path(value)
            for original, destination in roots:
                if path.is_absolute() and path.is_relative_to(original):
                    return str(destination / path.relative_to(original))
                if not path.is_absolute() and original.is_relative_to(config.ROOT_DIR):
                    prefix = original.relative_to(config.ROOT_DIR)
                    if path.is_relative_to(prefix) and prefix.parts:
                        return str(destination / path.relative_to(prefix))
        return value

    json_files = list((target / "studio").glob("ocr-*/**/*.json"))
    json_files.extend((target / "models").glob("trained/*/release.json"))
    preference = target / "studio/history/private/preferences.json"
    if preference.exists():
        json_files.append(preference)
    for p in json_files:
        data = read_json(p)
        updated = rebase(data)
        if updated != data:
            write_json(p, updated)
    with sqlite3.connect(target / "studio/history/private/studio.sqlite3") as db:
        for operation, output in db.execute("SELECT id,output FROM operations").fetchall():
            updated = rebase(output)
            if updated != output:
                db.execute("UPDATE operations SET output=? WHERE id=?", (updated, operation))
        for operation, model, arguments in db.execute("SELECT operation,model,arguments FROM job_progress").fetchall():
            if arguments:
                arguments = json.dumps(rebase(json.loads(arguments)), ensure_ascii=False)
            db.execute(
                "UPDATE job_progress SET model=?,arguments=? WHERE operation=?", (rebase(model), arguments, operation)
            )
        for name, manifest in db.execute("SELECT name,manifest FROM model_releases").fetchall():
            updated = json.dumps(rebase(json.loads(manifest)), ensure_ascii=False)
            db.execute("UPDATE model_releases SET manifest=? WHERE name=?", (updated, name))
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("قاعدة النسخة المستعادة لم تجتز التحقق.")
    return f"استُعيدت النسخة في مجلد مستقل: {target}"
