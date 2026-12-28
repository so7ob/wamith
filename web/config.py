"""Shared studio paths and semantic colors."""

import os
import sys
import tempfile
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
VENV_PYTHON = ROOT_DIR / ".venv" / "Scripts" / "python.exe"
PYTHON = str(VENV_PYTHON if VENV_PYTHON.is_file() else Path(sys.executable))
# Pillow loads FriBiDi at runtime on Windows. Include the virtual environment's
# DLL directory even when the script is started without activating the venv.
if VENV_PYTHON.is_file():
    os.environ["PATH"] = str(VENV_PYTHON.parent) + os.pathsep + os.environ.get("PATH", "")
WEB_DIR = ROOT_DIR / "web"
# Development instances own their writable data. The original instance uses the old paths.
STUDIO_HOME = Path(os.getenv("WAMITH_HOME") or os.getenv("WARAQA_STUDIO_HOME") or
                   Path.home() / ".local/share/wamith").expanduser().resolve()
DATA_DIR = STUDIO_HOME / "data"
TRAIN_DIR = ROOT_DIR / "train"
EVAL_DIR = ROOT_DIR / "eval"
RUNS_DIR = STUDIO_HOME / "runs"
MODELS_DIR = Path(os.getenv("WAMITH_MODELS") or STUDIO_HOME / "models").expanduser().resolve()
MODEL_DIR = MODELS_DIR / "waraqa"
TRAINED_MODELS_DIR = MODELS_DIR / "trained"
OUTPUT_DIR = STUDIO_HOME / "studio" if STUDIO_HOME != ROOT_DIR else RUNS_DIR / "studio"
HISTORY_DIR = OUTPUT_DIR / "history"
TRAINING_DIR = HISTORY_DIR / "training"
FONTS_DIR = DATA_DIR / "fonts"
STANDARD_MODELS = ("v1", "v1-int8")
MAX_WORKERS = max(2, min(61, os.cpu_count() or 1))
EMPTY_READER = '<div class="studio-empty">ارفع ملفاً وابدأ القراءة لعرض الصفحات هنا.</div>'
EMPTY_BOOK = '<div class="studio-empty">سيظهر الكتاب المنسّق بعد انتهاء التحويل.</div>'
ARTIFACTS = ("book.docx", "book.epub", "book.html", "book.md", "book.txt", "searchable.pdf", "book.jsonl")

# Make the source tree importable even when the project is not installed in editable mode.
if (ROOT_DIR / "src/waraqa").is_dir():
    sys.path.insert(0, str(ROOT_DIR / "src"))


def project_path(value: str) -> Path:
    value = str(value or "").strip().strip('"')
    if not value:
        raise ValueError("يرجى إدخال المسار المطلوب.")
    path = Path(os.path.expandvars(value)).expanduser()
    if not path.is_absolute() and STUDIO_HOME != ROOT_DIR and path.parts[0] in ("data", "models", "runs"):
        if (ROOT_DIR / path).resolve().is_relative_to(STUDIO_HOME):
            return (ROOT_DIR / path).resolve()
        if path.parts[0] == "models" and "WAMITH_MODELS" in os.environ:
            return (MODELS_DIR / Path(*path.parts[1:])).resolve()
        if path.parts[:2] == ("runs", "studio"):
            return (OUTPUT_DIR / Path(*path.parts[2:])).resolve()
        return (STUDIO_HOME / path).resolve()
    return (path if path.is_absolute() else ROOT_DIR / path).resolve()


def existing_path(value: str, *, directory: bool = False, suffix: str | None = None) -> Path:
    path = project_path(value)
    if not (path.is_dir() if directory else path.is_file()):
        raise ValueError(f"المسار غير موجود: {path}")
    if suffix and path.suffix.lower() != suffix:
        raise ValueError(f"الملف المطلوب بامتداد {suffix}: {path}")
    return path


def writable_path(value: str) -> Path:
    path = project_path(value)
    if STUDIO_HOME != ROOT_DIR and not path.is_relative_to(STUDIO_HOME):
        raise ValueError("مجلد الإخراج في النسخة التطويرية يجب أن يكون داخل مساحة الاختبار.")
    return path


def model_file(value: str) -> Path:
    return existing_path(value, suffix=".onnx")


def new_run(prefix: str) -> Path:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix=f"{prefix}-", dir=OUTPUT_DIR))


def scan_model_files(suffix: str) -> list[Path]:
    models = set(ROOT_DIR.glob(f"*{suffix}"))
    for folder in (MODELS_DIR, RUNS_DIR, ROOT_DIR / "checkpoints"):
        if folder.is_dir():
            models.update(folder.rglob(f"*{suffix}"))
    return sorted(
        (
            p
            for p in models
            if p.is_file() and not p.is_relative_to(MODEL_DIR / "book") and not (p.parent / ".building").exists()
        ),
        # Keep the original reader first when a trained export also supports quantization.
        key=lambda p: (not p.is_relative_to(MODEL_DIR), not p.is_relative_to(TRAINED_MODELS_DIR), str(p).casefold()),
    )


def scan_custom_models() -> list[str]:
    return [str(path) for path in scan_model_files(".onnx")]


ROLE_STYLE = {
    "header": ("ترويسة / تذييل", "#896caa"),
    "pagenum": ("ترقيم مطبوع", "#896caa"),
    "heading": ("عنوان", "#aa7739"),
    "body": ("نص أساسي", "#387e72"),
    "matn": ("متن", "#387e72"),
    "sharh": ("شرح", "#537eaa"),
    "footnote": ("حاشية", "#a75f69"),
    "marginalia": ("هامش", "#a75f69"),
    "poetry": ("شعر", "#729449"),
    "table": ("جدول", "#a16e87"),
    "caption": ("تعليق", "#748396"),
    "figure_text": ("نص شكل", "#748396"),
    "code": ("شيفرة", "#748396"),
    "other": ("أخرى", "#748396"),
}
