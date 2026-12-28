"""Local extraction of an existing PDF text layer with line bounding boxes."""

import hashlib
import math
from pathlib import Path

from .book_manager import write_json
from .importer import page_selection


def extract_native(source, destination, spec):
    import pymupdf

    from waraqa.bidi import paragraph_base, visual_label
    from waraqa.book.page import Line, Page, Source

    source = Path(source).resolve()
    folder = Path(destination) / "pages"
    folder.mkdir(parents=True, exist_ok=True)
    with source.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    with pymupdf.open(source) as doc:
        numbers = page_selection(spec or "", len(doc))
        for i, number in enumerate(numbers, 1):
            pdf = doc[number - 1]
            scale = min(2.0, 2400 / max(pdf.rect.width, pdf.rect.height))
            width, height = math.ceil(pdf.rect.width * scale), math.ceil(pdf.rect.height * scale)
            lines = []
            for block in pdf.get_text("dict")["blocks"]:
                if block["type"] != 0:
                    continue
                for raw in block["lines"]:
                    text = "".join(s["text"] for s in raw["spans"]).strip()
                    if not text:
                        continue
                    bbox = pymupdf.Rect(raw["bbox"]) * pdf.rotation_matrix
                    box = (
                        max(0, round(bbox.x0 * scale)),
                        max(0, round(bbox.y0 * scale)),
                        min(width, round(bbox.x1 * scale)),
                        min(height, round(bbox.y1 * scale)),
                    )
                    if box[0] >= box[2] or box[1] >= box[3]:
                        continue
                    lines.append(Line(box, text, visual_label(text, paragraph_base(text)), start=True))
            if not lines:
                raise ValueError(f"الصفحة {number} بلا طبقة نصية قابلة للاستخراج. اختر مسار OCR.")
            # Use the PDF's own block/line order, retaining logical text and geometry.
            page = Page(
                f"p{i:04d}",
                width,
                height,
                lines,
                list(range(len(lines))),
                [],
                [],
                source=Source(str(source), number - 1, scale, has_text=True, sha256=digest),
            )
            write_json(folder / f"{page.name}.json", page.to_dict())
            print(f"page {i}: {page.name}", flush=True)
