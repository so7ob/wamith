"""Session state, book library and page edits."""

import json
import os
import threading
from collections import OrderedDict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from web.config import OUTPUT_DIR

_library_lock = threading.RLock()


class LazyPages(Sequence):
    """Keep page references and materialize only requested pages in a session."""

    def __init__(self, paths, source, index=None):
        self.paths = tuple(paths)
        self.source = source
        self.cache = OrderedDict()
        self.pinned = set()
        self.repaired = set()
        self.index = dict(index or {})

    def __len__(self):
        return len(self.paths)

    def __getitem__(self, index):
        if isinstance(index, slice):
            return [self[i] for i in range(*index.indices(len(self)))]
        if index < 0:
            index += len(self)
        if index < 0 or index >= len(self):
            raise IndexError(index)
        if index not in self.cache:
            from waraqa.book.page import Page

            from .reading_order import restore_inline_notes

            page = Page.from_dict(read_json(self.paths[index]))
            # Old exports store absolute paths to their sources. Prefer the local book copy.
            if page.source is not None and self.source.suffix.lower() == ".pdf":
                from dataclasses import replace

                page.source = replace(page.source, pdf=str(self.source))
            elif page.image_path and self.source.suffix.lower() != ".pdf":
                page.image_path = str(self.source)
            if restore_inline_notes(page):
                self.repaired.add(index)
                self.pinned.add(index)
            self.cache[index] = page
            self.index[page.name] = {"number": page.page_number or index + 1, "printed": page.printed_page}
            if len(self.cache) > 12 + len(self.pinned):
                oldest = next(i for i in self.cache if i not in self.pinned and i != index)
                del self.cache[oldest]
        self.cache.move_to_end(index)
        return self.cache[index]

    def label(self, index):
        page = self.cache.get(index)
        if page is None:
            info = self.index.get(self.paths[index].stem, {})
            return f"الصفحة {info.get('number', index + 1)}" + (
                f" · مطبوع {info['printed']}" if info.get("printed") else ""
            )
        return f"الصفحة {page.page_number or index + 1}" + (
            f" · مطبوع {page.printed_page}" if page.printed_page else ""
        )


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path: Path, data) -> None:
    temporary = path.with_suffix(f".{uuid4().hex}.tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, path)


def library_choices():
    books = []
    for entry in OUTPUT_DIR.glob("ocr-*/studio.json"):
        try:
            info = read_json(entry)
            if not (entry.parent / info["revision"] / "book.html").is_file():
                continue
            stamp = datetime.fromtimestamp(entry.stat().st_mtime)
            label = f"{info['title']}  ·  {info['count']} صفحة  ·  {stamp:%Y/%m/%d %H:%M}"
            books.append((stamp, label, entry.parent.name))
        except (ValueError, OSError, KeyError, TypeError):
            continue
    return [(label, key) for _, label, key in sorted(books, reverse=True)]


@dataclass
class BookSession:
    directory: Path
    title: str
    page_breaks: bool
    separator: str
    pages: list
    source: Path
    revision: str = "exports"
    current: int = 0
    dirty: bool = False
    edited_pages: set[int] = field(default_factory=set)
    dirty_pages: set[int] = field(default_factory=set)

    @property
    def original(self) -> Path:
        return self.directory / "original"

    @property
    def previews(self) -> Path:
        return self.directory / "previews"

    @property
    def output(self) -> Path:
        return self.directory / self.revision

    def publish(self, revision=None):
        """Commit the pointer only after all revision files have been written."""
        with _library_lock:
            path = self.directory / "studio.json"
            if path.is_file() and read_json(path)["revision"] != self.revision:
                raise ValueError("حُفظت مراجعة أحدث في نافذة أخرى. افتح الكتاب من المكتبة مجدداً.")
            write_json(
                path,
                {
                    "title": self.title,
                    "source": self.source.name,
                    "page_breaks": self.page_breaks,
                    "separator": self.separator,
                    "count": len(self.pages),
                    "page_index": {
                        p.name: {"number": p.page_number or i + 1, "printed": p.printed_page}
                        for i, p in enumerate(self.pages)
                    },
                    "current": self.current,
                    "revision": revision or self.revision,
                    "edited_pages": sorted(self.edited_pages),
                },
            )
            if revision:
                self.revision = revision
                self.dirty = False

    def remember_position(self):
        with _library_lock:
            path = self.directory / "studio.json"
            info = read_json(path)
            if info["revision"] == self.revision:
                info["current"] = self.current
                write_json(path, info)


def source_image(page, *, preview=False):
    """Use the OCR resolution for training and exports, a bounded one for the viewer."""
    from PIL import Image

    from waraqa.book.source import colour_or_gray

    factor = min(1, 1800 / page.width, 2200 / page.height) if preview else 1
    if page.source is not None:
        import pypdfium2 as pdfium

        with _library_lock:
            document = pdfium.PdfDocument(page.source.pdf)
            try:
                image = document[page.source.index].render(scale=page.source.scale * factor).to_pil().copy()
            finally:
                document.close()
    else:
        with Image.open(page.image_path) as source:
            image = colour_or_gray(source)
    if page.rotation:
        image = image.rotate(page.rotation, expand=True)
    target = (max(1, round(page.width * factor)), max(1, round(page.height * factor)))
    if image.size != target:
        image = image.resize(target, Image.Resampling.LANCZOS)
    return image.convert("RGB")


def page_image(book: BookSession, page):
    from PIL import Image

    cached = book.previews / f"{page.name}.jpg"
    if cached.is_file():
        try:
            with Image.open(cached) as image:
                return image.copy()
        except OSError:
            pass
    image = source_image(page)
    book.previews.mkdir(exist_ok=True)
    temporary = cached.with_suffix(f".{uuid4().hex}.jpg")
    image.save(temporary, quality=94)
    os.replace(temporary, cached)
    return image


def apply_edits(book: BookSession, payload: str) -> None:
    if not payload:
        return
    from waraqa.bidi import paragraph_base, visual_label

    page = book.pages[book.current]
    data = json.loads(payload)
    if (
        data.get("page") != page.name
        or data.get("session") != book.directory.name
        or data.get("revision", book.revision) != book.revision
    ):
        raise ValueError("تغيّرت الصفحة. أعد المحاولة بعد ظهور الصفحة الحالية.")
    edits = data["edits"]
    if edits and isinstance(book.pages, LazyPages):
        book.pages.pinned.add(book.current)
    for idx, line in enumerate(page.lines):
        key = f"line-{idx}"
        if key not in edits:
            continue
        text = str(edits[key]).replace("\r", "").replace("\n", " ").strip()
        if text != line.text:
            old = line.text
            line.text = text
            line.visual = visual_label(text, paragraph_base(text))
            book.dirty = True
            book.edited_pages.add(book.current)
            book.dirty_pages.add(book.current)
            if str(line.role) == "table" and old:
                for asset_idx, asset in enumerate(page.assets):
                    if asset.label != "table":
                        continue
                    from waraqa.book.geometry import contains_center

                    if not contains_center(asset.box, line.box):
                        continue
                    matches = [(r, c) for r, row in enumerate(asset.cells) for c, cell in enumerate(row) if old in cell]
                    if len(matches) == 1:
                        r, c = matches[0]
                        cell_key = f"cell-{asset_idx}-{r}-{c}"
                        if edits.get(cell_key, asset.cells[r][c]) == asset.cells[r][c]:
                            edits[cell_key] = asset.cells[r][c].replace(old, text, 1)
    for a, asset in enumerate(page.assets):
        for r, row in enumerate(asset.cells):
            for c, cell in enumerate(row):
                key = f"cell-{a}-{r}-{c}"
                if key not in edits:
                    continue
                text = str(edits[key]).replace("\r", "").strip()
                if text != cell:
                    from waraqa.book.geometry import contains_center

                    matches = [
                        line
                        for line in page.lines
                        if str(line.role) == "table" and line.text == cell and contains_center(asset.box, line.box)
                    ]
                    if len(matches) == 1:
                        matches[0].text = text
                        matches[0].visual = visual_label(text, paragraph_base(text))
                    row[c] = text
                    book.dirty = True
                    book.edited_pages.add(book.current)
                    book.dirty_pages.add(book.current)


def page_choices(book: BookSession):
    if isinstance(book.pages, LazyPages):
        return [(book.pages.label(i), i) for i in range(len(book.pages))]
    return [
        (f"الصفحة {page.page_number or i + 1}" + (f" · مطبوع {page.printed_page}" if page.printed_page else ""), i)
        for i, page in enumerate(book.pages)
    ]
