"""OCR orchestration and isolated model workers."""

import argparse
import json
import re
import shutil
import unicodedata
from contextlib import ExitStack
from difflib import SequenceMatcher
from pathlib import Path

from web.config import ARTIFACTS, MODEL_DIR, OUTPUT_DIR, PYTHON, existing_path, new_run

from .book_manager import BookSession, LazyPages, read_json
from .corrections import record_book
from .exporter import export_book, searchable_output, standalone_html
from .model_catalog import local_reader
from .model_manager import ocr_model_args
from .reading_order import restore_inline_notes
from .runner import ProcessManager, worker_command


def _normalize(text):
    text = unicodedata.normalize("NFKC", text)
    return "".join(c for c in text.casefold() if c.isalnum())


def _json_boxes(record):
    """Read detailed JSONL variants. Waraqa's compact records usually lack boxes."""
    for node in record.get("lines") or record.get("blocks") or []:
        if not isinstance(node, dict):
            continue
        if node.get("lines"):
            yield from _json_boxes(node)
            continue
        box = node.get("box") or node.get("bbox")
        if not box and "x0" in node:
            box = [node.get(k) for k in ("x0", "y0", "x1", "y1")]
        if isinstance(box, list) and len(box) == 4 and all(isinstance(x, (int, float)) for x in box):
            yield node.get("text", ""), box, node.get("role") or node.get("label") or "body"


def _pdf_boxes(page):
    import pymupdf

    for block in page.get_text("dict", flags=0)["blocks"]:
        for row in block.get("lines", []):
            rect = pymupdf.Rect(row["bbox"]) * page.rotation_matrix
            text = "".join(span["text"] for span in row["spans"])
            yield text, tuple(rect), "body"


def _map_box(box, size, target, angle=0):
    """Transform unrotated PDF view or JSON coordinates to the displayed image."""
    w, h = size
    x, y, u, v = box
    if max(box) > 1:
        x, y, u, v = x / w, y / h, u / w, v / h
    for _ in range(angle // 90):
        x, y, u, v = y, 1 - u, v, 1 - x
    return tuple(round(min(1, max(0, z)) * dim) for z, dim in zip((x, y, u, v), target * 2))


def _match_lines(text, candidates, size):
    from waraqa.bidi import paragraph_base, visual_label
    from waraqa.book.page import Line
    from waraqa.book.roles import Role

    rows = [t.strip() for t in text.splitlines() if t.strip()]
    ordered = sorted(candidates, key=lambda item: (item[1][1], -item[1][2]))
    if not rows:
        rows = [item[0] for item in ordered]
    result = []
    for index, row in enumerate(rows):
        target = _normalize(row)

        def score(item, target=target, row=row, index=index):
            candidate, box, _ = item
            other = _normalize(candidate)
            similarity = float(row == candidate)
            if target and other:
                # PDF text layers may store Arabic glyphs in visual order.
                similarity = max(SequenceMatcher(None, target, s).ratio() for s in (other, other[::-1]))
            elif not candidate:
                similarity = 0.6
            position = (box[1] + box[3]) / (2 * size[1])
            return similarity, -abs(position - (index + 0.5) / len(rows)), box[2]

        match = max(ordered, key=score, default=None)
        box, role = (0, 0, 0, 0), "body"
        if match and score(match)[0] >= 0.60:
            ordered.remove(match)
            _, box, role = match
        role = {"title": "heading", "text": "body", "footer": "header", "page_number": "pagenum"}.get(role, role)
        if role not in Role._value2member_map_:
            role = "body"
        result.append(Line(box, row, visual_label(row, paragraph_base(row)), Role(role), start=True))
    return result


def _fallback_page(name, number, record, text, source, source_doc, searchable, index):
    from PIL import Image

    from waraqa.bidi import visual_label
    from waraqa.book.page import Line, Page, Source
    from waraqa.book.roles import Role
    from waraqa.book.source import DPI, MAX_SIDE

    angle = int(record.get("rotation", 0)) % 360
    origin = None
    if source_doc is not None:
        rect = source_doc[number - 1].rect
        scale = min(DPI / 72, MAX_SIDE / max(rect.width, rect.height))
        origin = Source(str(source), number - 1, scale)
        size = (round(rect.width * scale), round(rect.height * scale))
    else:
        with Image.open(source) as img:
            size = img.size
    if angle in (90, 270):
        size = size[::-1]
    coords = (record.get("width") or size[0], record.get("height") or size[1])
    candidates = [(t, _map_box(b, coords, size), r) for t, b, r in _json_boxes(record)]
    if not candidates and searchable is not None and index < len(searchable):
        pdf_page = searchable[index]
        view = (pdf_page.rect.width, pdf_page.rect.height)
        candidates = [(t, _map_box(b, view, size, angle), r) for t, b, r in _pdf_boxes(pdf_page)]
    parts = record.get("parts") or {}
    groups = {
        "headings": "heading",
        "headers": "header",
        "footnotes": "footnote",
        "marginalia": "marginalia",
        "matn": "matn",
        "sharh": "sharh",
        "poetry": "poetry",
    }
    roles = {}
    for key, role in groups.items():
        for part in parts.get(key, []):
            for phrase in part if isinstance(part, list) else [part]:
                roles[_normalize(phrase)] = Role(role)
    if text and parts.get("headers"):
        text = "\n".join([*parts["headers"], text])
    lines = _match_lines(text, candidates, size)
    for line in lines:
        if line.role == Role.BODY:
            line.role = roles.get(_normalize(line.text), line.role)
    printed = record.get("printed_page")
    if printed and not any(line.role == Role.PAGE_NUMBER for line in lines):
        lines.append(Line((0, 0, 0, 0), str(printed), visual_label(str(printed)), Role.PAGE_NUMBER))
    return Page(
        name,
        *size,
        lines,
        list(range(len(lines))),
        [],
        [],
        source=origin,
        rotation=angle,
        image_path=None if origin else str(source),
    )


def _split_text(folder, separator, records):
    """Match exact, rendered separators in order, including nonconsecutive and repeated PDF pages."""
    from waraqa.book.export import format_page_separator

    path = folder / "book.txt"
    if not separator or not path.is_file():
        return []
    text = path.read_text(encoding="utf-8-sig")
    parts = []
    cursor = 0
    for index, record in enumerate(records):
        marker = format_page_separator(separator, record.get("page") or index + 1, record.get("printed_page"))
        start = text.find(marker, cursor)
        if start < 0 and not record.get("printed_page") and "{printed_page}" in separator:
            # A TXT-only recovery cannot know the printed page until it reads the separator.
            template = format_page_separator(separator, record.get("page") or index + 1, "__PRINTED__")
            pattern = re.escape(template).replace("__PRINTED__", r"([^\n]+?)")
            match = re.compile(r"(?m)^" + pattern + r"$").search(text, cursor)
            if match:
                record["printed_page"] = match.group(1)
                start, marker = match.start(), match.group()
        if start < 0:
            return []
        if index:
            parts.append(text[cursor:start].strip())
        cursor = start + len(marker)
    parts.append(text[cursor:].strip())
    return parts


def load_book(directory, title, page_breaks, separator, source, revision="exports", selection=None):
    from waraqa.book.page import Page
    from waraqa.book.source import parse_page_range

    folder = directory / revision
    if revision == "exports" and not (folder / "pages").is_dir():
        folder = directory / "original"
    manifest = directory / "original" / "manifest.json"
    records_file = folder / "book.jsonl"
    records = []
    if records_file.is_file():
        records = [json.loads(s) for s in records_file.read_text(encoding="utf-8-sig").splitlines() if s.strip()]
    names = [item["id"] for item in read_json(manifest)["pages"]] if manifest.exists() else []
    if not names:
        names = [record.get("name") or f"p{i:04d}" for i, record in enumerate(records, 1)]
    if not names:
        names = [p.stem for p in sorted((folder / "pages").glob("*.json"))]
    with ExitStack() as stack:
        original_pdf = searchable = None
        numbers = parse_page_range(selection) if selection else []
        if not names or any(not (folder / "pages" / f"{name}.json").is_file() for name in names):
            import pymupdf

            if source.suffix.lower() == ".pdf":
                original_pdf = stack.enter_context(pymupdf.open(source))
                if not numbers:
                    numbers = list(range(1, len(original_pdf) + 1))
            layer = folder / "searchable.pdf"
            searchable = stack.enter_context(pymupdf.open(layer)) if layer.exists() else original_pdf
            if not names:
                names = [f"p{i + 1:04d}" for i in range(len(numbers) or 1)]
        while len(records) < len(names):
            idx = len(records)
            records.append({"page": numbers[idx] if idx < len(numbers) else idx + 1})
        parts = _split_text(folder, separator, records) if any(not r.get("text") for r in records) else []
        pages = []
        for i, name in enumerate(names):
            path = folder / "pages" / f"{name}.json"
            if path.is_file():
                page = Page.from_dict(read_json(path))
            else:
                record = records[i]
                number = int(record.get("page") or (numbers[i] if i < len(numbers) else i + 1))
                text = record.get("text") or (parts[i] if i < len(parts) else "")
                page = _fallback_page(
                    name,
                    number,
                    record,
                    text,
                    source,
                    original_pdf,
                    searchable,
                    number - 1 if searchable is original_pdf else i,
                )
            pages.append(page)
    if not pages:
        raise ValueError("لم ينتج المحرك صفحات قابلة للمعاينة.")
    book = BookSession(directory, title, page_breaks, separator, pages, source, revision)
    for page in pages:
        if restore_inline_notes(page):
            book.dirty = True
    return book


def open_book(key, *, restore_drafts=True, revision_override=None):
    if not key or not re.fullmatch(r"ocr-[a-zA-Z0-9_-]+", key):
        raise ValueError("اختر كتاباً من المكتبة.")
    directory = OUTPUT_DIR / key
    info = read_json(directory / "studio.json")
    source = directory / Path(info["source"]).name
    revision = revision_override or info["revision"]
    if Path(revision).name != revision or not (revision == "exports" or revision.startswith("revision-")):
        raise ValueError("مرجع المراجعة غير صالح.")
    folder = directory / revision / "pages"
    if revision == "exports" and not folder.is_dir():
        folder = directory / "original/pages"
    manifest = directory / "original/manifest.json"
    entries = read_json(manifest)["pages"] if manifest.is_file() else []
    names = [item["id"] for item in entries]
    index = info.get("page_index", {})
    if not index:
        for item in entries:
            match = re.search(r"_p(\d+)$", item.get("source_name") or "")
            if match:
                index[item["id"]] = {"number": int(match[1]), "printed": None}
    if not names:
        names = [p.stem for p in sorted(folder.glob("*.json"))]
    paths = [folder / f"{name}.json" for name in names if Path(name).name == name]
    if paths and len(paths) == len(names) == info["count"] and all(p.is_file() for p in paths):
        book = BookSession(
            directory,
            info["title"],
            info["page_breaks"],
            info["separator"],
            LazyPages(paths, source, index),
            source,
            revision,
        )
    else:
        book = load_book(directory, info["title"], info["page_breaks"], info["separator"], source, revision)
    book.current = max(0, min(info["current"], len(book.pages) - 1))
    from .library import metadata

    book.title = metadata(key).get("title") or book.title
    book.edited_pages = set(info["edited_pages"]) if revision == info["revision"] else set()
    book.pages[book.current]
    if restore_drafts:
        from .drafts import restore_current

        restore_current(book)
    if isinstance(book.pages, LazyPages) and book.pages.repaired:
        book.dirty = True
    return book


def convert_ocr(
    upload,
    pages,
    workers,
    version,
    custom,
    breaks,
    title,
    separator,
    whole_page=False,
    no_crop=False,
    no_split=False,
    read_mode="ocr",
    operation_id=None,
):
    """Stream the CLI, then expose the original and editable exports."""

    from waraqa.book.export import format_page_separator

    job = ProcessManager("قراءة ملف", title or (Path(upload).name if upload else ""))
    if operation_id is not None:
        job.record.id = int(operation_id)
    try:
        if not upload:
            raise ValueError("اختر ملفاً لبدء القراءة.")
        source = existing_path(upload)
        format_page_separator(separator, 1, "١")
        is_pdf = source.suffix.lower() == ".pdf"
        with job:
            directory = new_run("ocr")
            job.record.output = directory
            # Keep the uploaded source alongside this run for later revisions.
            local = directory / source.name
            shutil.copy2(source, local)
            from .history import job_progress
            from .importer import page_selection

            if is_pdf:
                import pypdfium2 as pdfium

                with pdfium.PdfDocument(local) as doc:
                    total = len(page_selection(pages or "", len(doc)))
            else:
                total = 1
            args = [
                str(local),
                pages,
                workers,
                version,
                custom,
                breaks,
                title,
                separator,
                whole_page,
                no_crop,
                no_split,
                read_mode,
            ]
            job.progress = {
                "total": total,
                "completed": 0,
                "model": custom or version,
                "arguments": json.dumps(args, ensure_ascii=False),
            }
            job_progress(job.record.id, **job.progress)
            title = title.strip() or source.stem
            destination = directory / "original"
            model_args = ocr_model_args(version, custom) if read_mode != "native" else []
            if is_pdf and read_mode == "native":
                command = worker_command("--extract-native", local, destination, pages or "")
            elif is_pdf or whole_page:
                command = [
                    PYTHON,
                    "-u",
                    "-m",
                    "waraqa.cli",
                    str(local),
                    "--out",
                    str(destination),
                    "--workers",
                    str(int(workers)),
                    f"--title={title}",
                    f"--page-separator={separator}",
                    "--confidence",
                    *model_args,
                ]
                if is_pdf and pages.strip():
                    command += ["--pages", pages.strip()]
                if MODEL_DIR.is_dir():
                    command += ["--model-dir", str(MODEL_DIR)]
                if whole_page:
                    command.append("--page")
                if breaks:
                    command.append("--page-breaks")
            else:
                command = worker_command(
                    "--read-line",
                    local,
                    destination,
                    *model_args,
                    *(["--no-crop"] if no_crop else []),
                    *(["--no-split"] if no_split else []),
                )
            for log in job.run(command):
                yield log, None
            book = load_book(
                directory, title, breaks, separator, source=local, selection=pages.strip() if is_pdf else None
            )
            initial = book.output
            if not book.dirty and (book.original / "book.html").is_file():
                initial.mkdir()
                for name in ARTIFACTS:
                    artifact = book.original / name
                    if artifact.is_file():
                        shutil.copy2(artifact, initial / name)
                (initial / "book.html").write_text(standalone_html(book.original / "book.html"), encoding="utf-8")
                if not (initial / "searchable.pdf").is_file():
                    searchable_output(book, initial / "searchable.pdf")
            else:
                export_book(book, initial)
                book.dirty = False
            job.progress["completed"] = len(book.pages)
            job_progress(job.record.id, **job.progress, current=book.pages[-1].name)
            book.publish()
            from .library import modify

            modify(book.directory.name, model="طبقة PDF النصية" if read_mode == "native" else custom or version)
            record_book(book, job)
        yield job.append(f"\nالمخرجات: {initial}\n"), book
    except Exception as exc:
        yield job.append(f"\n⚠ {exc}\n"), None


def read_line_worker(args):
    """Use the same crops and recognition as the CLI, retaining real source boxes."""
    from waraqa import Waraqa
    from waraqa.book.page import Line, Page
    from waraqa.ocr import line_crops, normalize_contrast, to_gray

    model = Path(args.model) if args.model else local_reader(args.version)
    lines = MODEL_DIR / "book/lines.onnx"
    reader = (
        Waraqa(model, lines=lines if lines.is_file() else None) if model.is_file() else Waraqa.from_hub(args.version)
    )
    gray = to_gray(args.read_line[0])
    height, width = gray.shape
    boxes = []
    if args.no_crop:
        crops = [normalize_contrast(gray, gentle=True)]
        boxes.append((0, 0, width, height))
    else:
        finder = reader.finder.detect if reader.finder and not args.no_split else None
        crops = line_crops(gray, not args.no_split, finder, boxes=boxes)
    # Input crops are already normalized and framed just as in Waraqa.recognize().
    from waraqa.ocr import scale_to_height

    reads = reader._recognize_lines([scale_to_height(crop, reader.line_height, reader.max_width) for crop in crops])
    if len(boxes) != len(reads):
        raise RuntimeError("لم تتطابق إحداثيات الأسطر مع نتائج القراءة.")
    lines = [Line(box, rec.text, rec.visual, start=(idx == 0)) for idx, (box, rec) in enumerate(zip(boxes, reads))]
    page = Page(
        "p0001",
        width,
        height,
        lines,
        list(range(len(lines))),
        [],
        [],
        image_path=str(Path(args.read_line[0]).resolve()),
    )
    destination = Path(args.read_line[1]) / "pages"
    destination.mkdir(parents=True)
    (destination / "p0001.json").write_text(json.dumps(page.to_dict(), ensure_ascii=False), encoding="utf-8")
    (destination.parent / "confidence.json").write_text(
        json.dumps({"p0001": [{"text": rec.text, "score": rec.confidence} for rec in reads]}, ensure_ascii=False),
        encoding="utf-8",
    )
    print("\n".join(rec.text for rec in reads), flush=True)


def internal_worker():
    parser = argparse.ArgumentParser()
    parser.add_argument("--export", type=Path)
    parser.add_argument("--export-selection", type=Path)
    parser.add_argument("--extract-native", nargs=3)
    parser.add_argument("--read-line", nargs=2)
    parser.add_argument("--resolve-reader", nargs=2)
    parser.add_argument("--resolve-lines")
    parser.add_argument("--model")
    parser.add_argument("--version", default="v1")
    parser.add_argument("--no-crop", action="store_true")
    parser.add_argument("--no-split", action="store_true")
    args = parser.parse_args()
    if args.extract_native:
        from .native_pdf import extract_native

        extract_native(*args.extract_native)
    elif args.export_selection:
        from .selection_export import export_selection

        export_selection(args.export_selection)
    elif args.export:
        from .exporter import export_snapshot

        export_snapshot(args.export)
    elif args.resolve_reader:
        from huggingface_hub import hf_hub_download

        from waraqa.ocr import HUB_REPO, hub_config

        version, destination = args.resolve_reader
        hub_config(HUB_REPO)
        path = hf_hub_download(HUB_REPO, f"models/{version}.onnx", local_dir=MODEL_DIR)
        Path(destination).write_text(path, encoding="utf-8")
        print(path, flush=True)
    elif args.resolve_lines:
        from huggingface_hub import hf_hub_download

        from waraqa.ocr import AUX_HUB_REPO, HUB_REPO, LINE_FINDER

        try:
            path = hf_hub_download(HUB_REPO, LINE_FINDER, local_dir=MODEL_DIR)
        except Exception:
            path = hf_hub_download(AUX_HUB_REPO, LINE_FINDER, local_dir=MODEL_DIR)
        Path(args.resolve_lines).write_text(path, encoding="utf-8")
        print(path, flush=True)
    elif args.read_line:
        read_line_worker(args)


if __name__ == "__main__":
    internal_worker()
