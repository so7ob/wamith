"""Shared extraction and rendering, independent of the Studio and its settings."""
import hashlib
import re
import statistics
import unicodedata
from collections import Counter
from dataclasses import replace

import pymupdf
from PIL import Image, ImageOps

from .reading_order import restore_inline_notes
from .documents import InvalidDocument


def table_rows(grid):
    """Ignore empty slivers created by the two edges of a single ruled line."""
    rows = [[cell or "" for cell in row] for row in grid.extract()]
    if not rows:
        return []
    keep = []
    for col in range(len(rows[0])):
        cells = [row.cells[col] for row in grid.rows if row.cells[col] is not None]
        sliver = cells and all(box[2] - box[0] <= 3 for box in cells)
        if not sliver or any(row[col].strip() for row in rows):
            keep.append(col)
    return [[row[col] for col in keep] for row in rows]


def logical_arabic(text, box, trace):
    """Recover logical PDF text only when glyph evidence supports the reversal."""
    if not re.search(r"[\u0621-\u064a]", text):
        return text
    bounds = pymupdf.Rect(box)
    parts = []
    arabic = False
    for span in trace:
        if span["type"] == 3 or span.get("opacity") == 0:
            continue
        left, top, right, bottom = span["bbox"]
        if top >= bounds.y1 or bottom <= bounds.y0 or left >= bounds.x1 or right <= bounds.x0:
            continue
        chars = [chr(c[0]) for c in span["chars"] if 0 <= c[0] <= 0x10FFFF and pymupdf.Point(c[2]) in bounds]
        if not chars:
            continue
        arabic |= bool(span["bidi_lvl"] % 2)
        parts.append("".join(chars))
    candidate = "".join(parts).strip()
    if not arabic or not candidate or candidate == text:
        return text
    if Counter(text.split()) == Counter(candidate.split()):
        return text
    if Counter("".join(text.split())) != Counter("".join(candidate.split())):
        return text
    letters = re.findall(r"[\u0621-\u064a]", text)
    logical = re.findall(r"[\u0621-\u064a]", candidate)
    if len(letters) >= 3 and letters[::-1] == logical and logical != letters:
        return candidate
    return text


def native_page(pdf, source, *, save_crops=False, crops=None, trace=None):
    from waraqa.bidi import paragraph_base, visual_label
    from waraqa.book.page import Asset, Line, Page
    from waraqa.book.roles import Role
    from waraqa.book.rules import order_page

    matrix = pdf.rotation_matrix * pymupdf.Matrix(source.scale, source.scale)
    width, height = round(pdf.rect.width * source.scale), round(pdf.rect.height * source.scale)
    lines, sizes = [], []
    if trace is None:
        trace = pdf.get_texttrace()
    for block in pdf.get_text("dict", flags=0)["blocks"]:
        for row in block.get("lines", []):
            spans = row["spans"]
            text = "".join(s["text"] for s in spans if s.get("alpha", 255) > 0).strip()
            if not text:
                continue
            text = logical_arabic(text, row["bbox"], trace)
            box = tuple(round(c) for c in pymupdf.Rect(row["bbox"]) * matrix)
            if box[0] >= box[2] or box[1] >= box[3]:
                continue
            lines.append(Line(box, text, visual_label(text, paragraph_base(text)), start=True))
            sizes.append(max(span["size"] for span in spans))
    median = statistics.median(sizes) if sizes else 0
    for line, size in zip(lines, sizes):
        if size > median * 1.25 and len(line.text) < 140:
            line.role = Role.HEADING
        if line.box[1] > height * 0.88 and re.fullmatch(r"\d+", line.text):
            line.role = Role.PAGE_NUMBER
    assets = []
    drawings = pdf.get_drawings() if len(lines) > 1 else []
    if drawings:
        for grid in pdf.find_tables(paths=drawings).tables:
            rows = table_rows(grid)
            if not rows or len(rows[0]) < 2:
                continue
            box = tuple(round(c) for c in pymupdf.Rect(grid.bbox) * matrix)
            if any(re.search(r"[\u0600-\u06ff]", cell) for row in rows for cell in row):
                rows = [row[::-1] for row in rows]
            file = f"table-{source.index}-{len(assets)}.png"
            assets.append(Asset("table", box, file, 1.0, cells=rows))
            if save_crops:
                clip = pymupdf.Rect(grid.bbox) * pdf.rotation_matrix
                pix = pdf.get_pixmap(clip=clip, matrix=pymupdf.Matrix(source.scale, source.scale))
                crops[file] = pix.tobytes("png")
            for line in lines:
                x, y, u, v = line.box
                if box[0] <= (x + u) / 2 <= box[2] and box[1] <= (y + v) / 2 <= box[3]:
                    line.role = Role.TABLE
    order = order_page(
        [line.box for line in lines], [line.text for line in lines], width, height, [line.role for line in lines]
    )
    return Page(f"p{source.index + 1:04d}", width, height, lines, order, [], assets, source=source)


def usable_layer(pdf, page, images=None, trace=None):
    text = " ".join(line.text for line in page.lines)
    if not text.strip() or "(cid:" in text or "\ufffd" in text:
        return False
    if any(unicodedata.category(c) == "Co" or "\ufb50" <= c <= "\ufdff" or "\ufe70" <= c <= "\ufeff" for c in text):
        return False
    if any(
        span["type"] == 3 or span.get("opacity") == 0 for span in (trace if trace is not None else pdf.get_texttrace())
    ):
        return False
    if any(
        pymupdf.Rect(image["bbox"]).get_area() > pdf.rect.get_area() * 0.1
        for image in (images if images is not None else pdf.get_image_info())
    ):
        return False
    # Arabic words stored in visual order often turn the definite article into a suffix.
    words = re.findall(r"[\u0621-\u064a]{3,}", text)
    reversed_count = sum(w.endswith("لا") for w in words)
    return reversed_count < 2 or reversed_count <= sum(w.startswith("ال") for w in words)


def retry_uncertain(page, image, models):
    """Retry difficult lines on a separately normalized crop, keeping only stronger readings."""
    from waraqa.book.roles import Role
    from waraqa.ocr import to_luma_image

    scores = {(tuple(r["box"]), r["text"]): r for r in getattr(page, "_recognition_scores", [])}
    pending, crops = [], []
    rotated = to_luma_image(image).rotate(page.rotation, expand=True)
    for line in page.lines:
        record = scores.get((line.box, line.text))
        if not record or record["score"] >= 0.75 or line.role not in (Role.BODY, Role.SHARH, Role.HEADING):
            continue
        x, y, u, v = line.box
        if u > x and v > y:
            pending.append((line, record))
            crops.append(rotated.crop((x, y, u, v)))
    if crops:
        for (line, record), rec in zip(pending, models.reader.recognize(crops, crop=True, split=False)):
            if rec.text and rec.confidence > record["score"] + 0.08 and len(rec.text) >= len(line.text) * 0.8:
                line.text, line.visual = rec.text, rec.visual
                record.update(text=rec.text, score=rec.confidence)


def read_image(image, name, source, options, reader):
    from waraqa.book.analyze import analyze_page
    from waraqa.book.page import Line, Page

    models = reader.get(options.model, options.profile)
    analyzed = analyze_page(models, name, image, source)
    page = analyzed.page
    if not page.lines and not page.assets and image.width > image.height * 2:
        reads = models.reader.recognize([image], crop=True, split=False)
        if reads and reads[0].text:
            rec = reads[0]
            box = (0, 0, image.width, image.height)
            page = Page(name, image.width, image.height, [Line(box, rec.text, rec.visual)], [0], [], [], source=source)
            page._recognition_scores = [{"box": list(box), "text": rec.text, "score": rec.confidence}]
    if options.profile == "quality":
        retry_uncertain(page, image, models)
    restore_inline_notes(page)
    return page, analyzed.crops


def read_pages(path, ext, options, reader, checkpoint, progress):
    from waraqa.book.page import Source

    if ext == ".pdf":
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        with pymupdf.open(path, filetype="pdf") as doc:
            if doc.needs_pass:
                raise InvalidDocument("ملف PDF مشفر. استخدم نسخة غير محمية بكلمة مرور.")
            if not doc.page_count or doc.page_count > options.max_pages:
                raise InvalidDocument("عدد صفحات الملف خارج الحدود المسموحة.", 413)
            progress("reading", 0, doc.page_count)
            for i, pdf in enumerate(doc):
                checkpoint()
                side = max(pdf.rect.width, pdf.rect.height)
                if not 0 < side < 100000:
                    raise InvalidDocument("أبعاد صفحة PDF غير صالحة.")
                dpi, limit = {"quality": (260, 3200), "balanced": (200, 2200), "fast": (150, 1700)}[options.profile]
                scale = min(dpi / 72, limit / side)
                src = Source(str(path), i, scale, has_text=True, sha256=digest)
                images = pdf.get_image_info()
                crops = {}
                if options.mode != "ocr":
                    trace = pdf.get_texttrace()
                    native = native_page(pdf, src, save_crops=options.save_books, crops=crops, trace=trace)
                    if options.mode == "native" or usable_layer(pdf, native, images, trace):
                        yield native, crops, "native"
                        continue
                    if not native.lines and not images and not pdf.get_drawings():
                        yield native, {}, "native"
                        continue
                pix = pdf.get_pixmap(matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csRGB, alpha=False)
                image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                src = replace(src, has_text=False, scan=bool(images))
                page, crops = read_image(image, f"p{i + 1:04d}", src, options, reader)
                yield page, crops, "ocr"
    else:
        if options.mode == "native":
            raise InvalidDocument("الصورة تحتاج إلى وضع القراءة الآلية.")
        with Image.open(path) as original:
            count = getattr(original, "n_frames", 1)
            if count > options.max_pages:
                raise InvalidDocument("عدد إطارات الصورة يتجاوز الحد المسموح.", 413)
            progress("reading", 0, count)
            for i in range(count):
                checkpoint()
                original.seek(i)
                if original.width * original.height > 40_000_000:
                    raise InvalidDocument("أبعاد الصورة أكبر من الحد المسموح.", 413)
                image = ImageOps.exif_transpose(original).convert("RGB")
                limit = {"quality": 4000, "balanced": 2800, "fast": 1800}[options.profile]
                image.thumbnail((limit, limit))
                page, crops = read_image(image, f"p{i + 1:04d}", None, options, reader)
                page.image_path = str(path)
                yield page, crops, "ocr"


def render_pages(pages, markdown):
    from waraqa.book.book_rules import fix_book
    from waraqa.book.export import Block, blocks, heading_levels
    from waraqa.book.export import markdown as to_markdown
    from waraqa.book.render import BookRenderer
    from waraqa.book.roles import Role
    from waraqa.book.toc import table_of_contents

    fix_book(pages)
    # Preserve one-off headings even when a layout detector labels them as running headers.
    headers = Counter(line.text.strip() for p in pages for line in p.lines if line.role == Role.HEADER)
    for page in pages:
        for line in page.lines:
            if line.role == Role.HEADER and headers[line.text.strip()] == 1:
                line.role = Role.HEADING
    if not markdown:
        return [p.text for p in pages]
    renderer = BookRenderer(page_breaks=True)
    chunks = renderer.render(pages)
    levels = heading_levels(table_of_contents(renderer.headings, len(chunks)))
    output = []
    for page, chunk in zip(pages, chunks, strict=True):
        parts = []
        for block in blocks([chunk]):
            if block.kind == "figure":
                if block.caption:
                    parts.append(Block("paragraph", text=block.caption))
            elif block.kind != "ornament":
                parts.append(block)
        text = to_markdown(parts, levels).strip()
        output.append(text or page.text)
    return output


