"""Page-wise extraction for indexing, without generating unrelated book exports."""

import hashlib
import io
import re
import shutil
import statistics
import tempfile
import unicodedata
from collections import Counter
from dataclasses import replace
from pathlib import Path

import pymupdf
from PIL import Image, ImageOps

from web import config
from web.core.reading_order import restore_inline_notes

from .configuration import resolve_reader
from .documents import IMAGES, InvalidDocument, documents, identify


class Cancelled(Exception):
    pass


class Reader:
    """One resident set of ONNX sessions, replaced on model or profile change."""

    def __init__(self):
        self.models = None
        self.signature = None
        self.name = None
        self.loads = 0

    def get(self, name, profile):
        from waraqa.book.convert import ModelPaths, load_models_from_paths

        selected, reader = resolve_reader(name)
        aux = config.MODEL_DIR / "book"
        paths = [reader, *(aux / (file + ".onnx") for file in ("lines", "layout", "couplets", "english", "tables"))]
        signature = (profile, *((p, p.stat().st_mtime_ns, p.stat().st_size) for p in paths))
        if self.signature != signature:
            self.models = self.signature = self.name = None
            threads = min(config.MAX_WORKERS, 4 if profile == "fast" else 6)
            self.models = load_models_from_paths(ModelPaths(*(str(p) for p in paths)), threads=threads)
            self.signature = signature
            self.loads += 1
        self.name = selected
        return self.models


from wamith_engine.pipeline import (
    table_rows, logical_arabic, native_page, usable_layer, retry_uncertain,
    read_image, read_pages, render_pages,
)


def publish(path, filename, pages, crops, model, checkpoint):
    from web.core.book_manager import write_json
    from web.core.corrections import index_import
    from web.core.library import modify

    config.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="api-book-", dir=config.OUTPUT_DIR) as temp:
        directory = Path(temp)
        if len(pages) > 1 and pages[0].source is None:
            from waraqa.book.page import Source

            pdf_path = directory / "frames.pdf"
            with Image.open(path) as original, pymupdf.open() as doc:
                for index, page in enumerate(pages):
                    checkpoint()
                    original.seek(index)
                    frame = ImageOps.exif_transpose(original).convert("RGB")
                    frame.thumbnail((4000, 4000))
                    buffer = io.BytesIO()
                    frame.save(buffer, format="PNG")
                    pdf = doc.new_page(width=frame.width, height=frame.height)
                    pdf.insert_image(pdf.rect, stream=buffer.getvalue())
                    page.source = Source(str(pdf_path), index, 1.0, scan=True)
                    page.image_path = None
                doc.save(pdf_path)
            with pdf_path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            for page in pages:
                page.source = replace(page.source, sha256=digest)
            path = pdf_path
        book = _build_book(directory, path, filename, pages, crops, checkpoint)
        final = config.OUTPUT_DIR / ("ocr-" + directory.name.removeprefix("api-book-"))
        for page in pages:
            if page.source:
                page.source = replace(page.source, pdf=str(final / book.source.name))
            else:
                page.image_path = str(final / book.source.name)
            for folder in (book.original, book.output):
                write_json(folder / "pages" / (page.name + ".json"), page.to_dict())
        checkpoint()
        directory.rename(final)
        book.directory = final
        book.source = final / book.source.name
        book.publish()
        modify(final.name, model=model or "طبقة PDF النصية")
        index_import(final)
        return final.name


def _build_book(directory, path, filename, pages, crops, checkpoint):
    from web.core.book_manager import BookSession, write_json
    from web.core.exporter import export_book

    local = directory / ("source" + path.suffix)
    shutil.copyfile(path, local)
    book = BookSession(directory, Path(filename).stem, True, "--- ص {page} ---", pages, local)
    (book.original / "pages").mkdir(parents=True)
    (book.original / "assets").mkdir()
    for page in pages:
        if page.source:
            page.source = replace(page.source, pdf=str(local))
        else:
            page.image_path = str(local)
        write_json(book.original / "pages" / (page.name + ".json"), page.to_dict())
        if getattr(page, "_recognition_scores", None):
            folder = directory / "original.confidence"
            folder.mkdir(exist_ok=True)
            write_json(folder / (page.name + ".json"), page._recognition_scores)
    for name, crop in crops.items():
        dest = book.original / "assets" / name
        if isinstance(crop, bytes):
            dest.write_bytes(crop)
        else:
            crop.save(dest)
    checkpoint()
    export_book(book, book.output)
    checkpoint()
    return book


def extract(path, filename, mime, options, reader, checkpoint=lambda: None, *, progress=None):
    if progress is None:

        def progress(*args):
            pass

    ext = identify(path, filename, mime)
    markdown = options.output == "markdown"
    pages, methods, crops = [], [], {}
    if ext == ".pdf" or ext in IMAGES:
        for page, images, method in read_pages(path, ext, options, reader, checkpoint, progress):
            pages.append(page)
            methods.append(method)
            progress("reading", len(pages), None, reader.name if method == "ocr" else "")
            if options.save_books:
                crops.update(images)
        progress("formatting", len(pages), len(pages))
        texts = render_pages(pages, markdown)
    else:
        texts = []
        for text in documents(path, ext, markdown):
            checkpoint()
            texts.append(text)
            progress("reading", len(texts), None)
            if len(texts) > options.max_pages:
                raise InvalidDocument("عدد أقسام المستند يتجاوز الحد المسموح.", 413)
        methods = ["native"] * len(texts)
    progress("formatting", len(texts), len(texts))
    results = []
    for i, text in enumerate(texts):
        if not text.strip():
            continue
        metadata = {
            "page": i,
            "page_label": i + 1,
            "processing_engine": "waraqa-ocr",
            "extraction_method": methods[i],
            "file_name": filename,
        }
        if re.search(r"[\u0600-\u06ff]", text):
            metadata["language"] = "ar"
        if pages and pages[i].printed_page:
            metadata["printed_page"] = pages[i].printed_page
        if methods[i] == "ocr":
            metadata["model"] = reader.name
            scores = [item["score"] for item in getattr(pages[i], "_recognition_scores", [])]
            if scores:
                metadata["mean_line_confidence"] = round(statistics.mean(scores), 5)
        results.append({"page_content": text.strip(), "metadata": metadata})
    if not results:
        raise InvalidDocument("لم يُعثر على نص قابل للفهرسة في الملف.")
    checkpoint()
    if options.save_books and pages:
        progress("saving", len(pages), len(pages))
        book_id = publish(path, filename, pages, crops, reader.name if "ocr" in methods else None, checkpoint)
        for result in results:
            result["metadata"]["book_id"] = book_id
    return results, len(texts)
