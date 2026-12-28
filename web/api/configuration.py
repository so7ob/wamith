"""Persistent settings, local model allowlist and credential management."""

import hashlib
import hmac
import os
import secrets
from dataclasses import asdict, dataclass

from filelock import FileLock

from web import config
from web.core.book_manager import read_json, write_json
from web.core.model_catalog import inspect_model, local_models, local_reader
from web.core.settings import preferences

API_PORT = int(os.getenv("WAMITH_API_PORT") or os.getenv("WARAQA_API_PORT", "7862"))
if not 1 <= API_PORT <= 65535:
    raise ValueError("منفذ API خارج النطاق.")
BASE_URL = f"http://127.0.0.1:{API_PORT}"
PRIVATE = config.HISTORY_DIR / "private" / "api"
KEY_FILE = PRIVATE / "credential.json"
OPTIONS_FILE = PRIVATE / "settings.json"
RESOURCE_LOCK = config.RUNS_DIR / ".waraqa-compute.lock"


@dataclass(frozen=True)
class Options:
    model: str = ""
    profile: str = "quality"
    mode: str = "auto"
    output: str = "markdown"
    save_books: bool = False
    max_mb: int = 100
    max_pages: int = 500
    concurrency: int = 1

    def validate(self):
        if self.profile not in ("quality", "balanced", "fast") or self.mode not in ("auto", "ocr", "native"):
            raise ValueError("اختر وضع قراءة صالحاً.")
        if self.output not in ("markdown", "text"):
            raise ValueError("اختر تنسيقاً صالحاً.")
        if not 1 <= self.max_mb <= 512 or not 1 <= self.max_pages <= 2000 or not 1 <= self.concurrency <= 2:
            raise ValueError("تحقق من حدود الحجم والصفحات والتزامن.")
        resolve_reader(self.model)
        return self


def model_choices():
    return ["", *config.STANDARD_MODELS, *(name for name, kind, _ in local_models() if kind != "Safetensors")]


def resolve_reader(value):
    selected = value or preferences()["model"]
    if selected in config.STANDARD_MODELS:
        path = local_reader(selected)
    else:
        path = config.model_file(selected)
        if not path.is_relative_to(config.MODELS_DIR) or (path.parent / ".building").exists():
            raise ValueError("اختر نموذجاً محلياً منشوراً من مكتبة النماذج.")
        if not inspect_model(path):
            raise ValueError("ملف النموذج غير متوافق مع قارئ ورقة.")
    if not path.is_file():
        raise ValueError("ملف نموذج القراءة المحلي مفقود.")
    return selected, path


def get_options():
    return Options(**read_json(OPTIONS_FILE)) if OPTIONS_FILE.is_file() else Options()


def save_options(options):
    options.validate()
    PRIVATE.mkdir(parents=True, exist_ok=True)
    write_json(OPTIONS_FILE, asdict(options))


def issue_key(*, initial=False):
    PRIVATE.mkdir(parents=True, exist_ok=True)
    with FileLock(str(PRIVATE / "key.lock"), timeout=4):
        if initial and KEY_FILE.exists():
            return None
        key = "wq_" + secrets.token_urlsafe(32)
        write_json(KEY_FILE, {"sha256": hashlib.sha256(key.encode()).hexdigest()})
        return key


def revoke_key():
    PRIVATE.mkdir(parents=True, exist_ok=True)
    with FileLock(str(PRIVATE / "key.lock"), timeout=4):
        KEY_FILE.unlink(missing_ok=True)


def valid_key(key):
    try:
        digest = read_json(KEY_FILE)["sha256"]
    except (OSError, KeyError, ValueError):
        return False
    return hmac.compare_digest(digest, hashlib.sha256(key.encode()).hexdigest())


def resource_lock():
    RESOURCE_LOCK.parent.mkdir(parents=True, exist_ok=True)
    return FileLock(str(RESOURCE_LOCK), timeout=0, thread_local=False)
