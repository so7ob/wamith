"""Inspect local uploads and validate page selections before starting OCR."""

import hashlib
import re
from pathlib import Path

from .library import book_directory, entries


def page_selection(spec, total, parity="all"):
    if total < 1:
        raise ValueError("الملف بلا صفحات.")
    selected = []
    for part in spec.strip().split(",") if spec.strip() else [f"1-{total}"]:
        match = re.fullmatch(r"\s*(\d+)\s*(?:-\s*(\d+)\s*)?", part)
        if not match:
            raise ValueError("نطاق الصفحات غير صالح. مثال 1-20,25.")
        a = int(match[1])
        b = int(match[2] or match[1])
        if not 1 <= a <= b <= total:
            raise ValueError(f"النطاق خارج حدود الملف ({total} صفحة).")
        selected.extend(range(a, b + 1))
    selected = list(dict.fromkeys(n for n in selected if parity == "all" or n % 2 == (parity == "odd")))
    if not selected:
        raise ValueError("لا توجد صفحات مطابقة للنطاق والتصفية.")
    return selected


def inspect_upload(upload, number=1, duplicates=True):
    from PIL import Image, ImageOps

    if not upload:
        raise ValueError("اختر ملفاً.")
    path = Path(upload)
    if path.suffix.lower() == ".pdf":
        import pypdfium2 as pdfium

        with pdfium.PdfDocument(path) as doc:
            total = len(doc)
            number = max(1, min(total, int(number or 1)))
            page = doc[number - 1]
            try:
                scale = min(1.2, 950 / max(page.get_width(), page.get_height()))
                bitmap = page.render(scale=scale)
                try:
                    image = bitmap.to_pil().copy()
                finally:
                    bitmap.close()
                text = page.get_textpage()
                try:
                    native = bool(text.get_text_range().strip())
                finally:
                    text.close()
            finally:
                page.close()
            message = f"{total} صفحة · الصفحة {number} " + ("تحتوي طبقة نصية" if native else "بلا طبقة نصية ظاهرة")
    else:
        with Image.open(path) as src:
            total = getattr(src, "n_frames", 1)
            if total > 1:
                raise ValueError("هذه الصورة متعددة الإطارات. حوّلها إلى PDF لضمان حفظ كل الصفحات.")
            image = ImageOps.exif_transpose(src).convert("RGB")
            image.thumbnail((950, 950))
        message = "صورة واحدة"
    if duplicates:
        matches = [r for r in entries() if r["size"] == path.stat().st_size and r["available"]]
        if matches:
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            for row in matches:
                with (book_directory(row["id"]) / Path(row["source"]).name).open("rb") as stream:
                    if hashlib.file_digest(stream, "sha256").hexdigest() == digest:
                        message += f" · نسخة مطابقة محفوظة ({row['id']})"
                        break
    return image, total, message
