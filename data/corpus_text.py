"""Shared text checks for the studio and reader, without importing PyTorch."""

from pathlib import Path

from waraqa.alphabet import DEFAULT_ALPHABET, normalize_label
from waraqa.bidi import paragraph_base, visual_label


def encode_label(text: str, index: dict[str, int]) -> tuple[list[int], str] | None:
    norm = normalize_label(text)
    if not norm:
        return None
    visual = visual_label(norm, base=paragraph_base(norm))
    if any(ch not in index for ch in visual):
        return None
    return [index[ch] for ch in visual], norm


def read_corpus(path: Path, *, check_only: bool = False) -> list[str]:
    """Require a usable UTF-8 corpus before allocating an export or loading weights."""
    index = {ch: i + 1 for i, ch in enumerate(DEFAULT_ALPHABET)}
    lines = []
    usable = False
    nonempty = False
    hint = "أنشئ المدونة من «البيانات والخطوط» أو امسح مسارها عند التدريب بالصور الحقيقية وحدها."
    if not path.is_file():
        raise ValueError(f"ملف المدونة غير موجود في {path}. {hint}")
    try:
        with path.open(encoding="utf-8-sig") as stream:
            for raw in stream:
                if check_only and usable:
                    continue  # Finish decoding the file without retaining its contents.
                line = normalize_label(raw)
                if not line:
                    continue
                nonempty = True
                if not usable:
                    usable = encode_label(line, index) is not None
                if not check_only:
                    lines.append(line)
    except UnicodeDecodeError as exc:
        raise ValueError(f"تعذّرت قراءة المدونة {path}. احفظ النص بترميز UTF-8.") from exc
    if not nonempty:
        raise ValueError(f"المدونة فارغة في {path}. {hint}")
    if not usable:
        raise ValueError(f"لا يوجد سطر قابل للترميز بأبجدية النموذج في {path}. {hint}")
    return lines
