"""Generate portable book files and revision-specific PDF text layers."""

import base64
import copy
import json
import re
import tempfile
from pathlib import Path
from urllib.parse import unquote

from web.config import ARTIFACTS

from .book_manager import BookSession, page_image, write_json
from .corrections import record_book
from .runner import ProcessManager, worker_command


def standalone_html(path: Path) -> str:
    """Inline generated local PNG assets so HTML works both in iframe and as a download."""
    document = path.read_text(encoding="utf-8")

    def inline(match):
        asset = path.parent / unquote(match.group(1))
        if asset.is_file() and asset.resolve().is_relative_to((path.parent / "assets").resolve()):
            data = base64.b64encode(asset.read_bytes()).decode("ascii")
            return f'src="data:image/png;base64,{data}"'
        return match.group(0)

    return re.sub(r'src="(assets/[^"]+)"', inline, document)


def searchable_output(book: BookSession, destination: Path) -> None:
    """Reuse the PDF layer writer. Rasterize corrected native pages and image inputs."""
    import pikepdf

    from waraqa.book.page import Source
    from waraqa.book.searchable_pdf import write_searchable_pdf

    pages = copy.deepcopy(list(book.pages))
    raster_dir = destination.parent / "raster-sources"
    raster_dir.mkdir(exist_ok=True)
    for idx, page in enumerate(pages):
        for line in page.lines:
            x0, y0, x1, y1 = line.box
            if x1 <= x0 or y1 <= y0:
                line.visual = ""
        if page.source is None or idx in book.edited_pages:
            image = page_image(book, book.pages[idx])
            scale = page.source.scale if page.source else 1.0
            raster = raster_dir / f"{page.name}.pdf"
            image.save(raster, format="PDF", resolution=72 * scale)
            page.source = Source(str(raster), 0, scale, has_text=False, scan=True)
            page.image_path = None
            page.rotation = 0
    if write_searchable_pdf(pages, book.original / "pages", destination):
        return
    # A fully digital PDF is already searchable. Extract only the selected pages.
    with pikepdf.Pdf.new() as result:
        with pikepdf.Pdf.open(book.source) as source:
            for page in pages:
                result.pages.append(source.pages[page.source.index])
        result.save(destination)


def export_book(book: BookSession, destination: Path) -> None:
    """Regenerate all exports using the current edited page structures."""
    from waraqa.book.epub import write_epub
    from waraqa.book.export import write_docx, write_jsonl, write_markdown, write_text
    from waraqa.book.render import BookRenderer, html_document
    from waraqa.book.toc import table_of_contents

    destination.mkdir(parents=True, exist_ok=True)
    assets_dir = destination / "assets"
    assets_dir.mkdir(exist_ok=True)
    assets = {}
    for page in book.pages:
        for asset in page.assets:
            source = book.original / "assets" / asset.file
            if source.is_file():
                assets[asset.file] = source.read_bytes()
                (assets_dir / asset.file).write_bytes(assets[asset.file])
    renderer = BookRenderer(page_breaks=book.page_breaks)
    chunks = renderer.render(book.pages)
    toc = table_of_contents(renderer.headings, len(chunks))
    numbers = [p.page_number or idx for idx, p in enumerate(book.pages, start=1)]
    if book.page_breaks:
        body = "".join(
            f'<div class="page-marker" data-page="{n}">صفحة {n}</div>{chunk}' for n, chunk in zip(numbers, chunks)
        )
    else:
        body = "<hr/>".join(chunks)
    html_path = destination / "book.html"
    html_path.write_text(html_document(book.title, body), encoding="utf-8")
    html_path.write_text(standalone_html(html_path), encoding="utf-8")
    write_epub(destination / "book.epub", book.title, chunks, toc, assets)
    write_docx(
        destination / "book.docx",
        chunks,
        toc,
        book.title,
        destination,
        page_breaks=book.page_breaks,
        page_numbers=numbers,
    )
    write_markdown(destination / "book.md", chunks, toc, book.title, page_breaks=book.page_breaks, page_numbers=numbers)
    write_text(destination / "book.txt", book.pages, page_separator=book.separator)
    write_jsonl(destination / "book.jsonl", book.pages)
    page_dir = destination / "pages"
    page_dir.mkdir(exist_ok=True)
    for page in book.pages:
        (page_dir / f"{page.name}.json").write_text(json.dumps(page.to_dict(), ensure_ascii=False), encoding="utf-8")
    searchable_output(book, destination / "searchable.pdf")


def downloads(directory: Path) -> list[str]:
    return [str(directory / name) for name in ARTIFACTS if (directory / name).is_file()]


def save_revision(book):
    """Send a frozen edit snapshot to the worker. Publish only complete output."""
    with ProcessManager("حفظ مراجعة", book.title) as job:
        destination = Path(tempfile.mkdtemp(prefix="revision-", dir=book.directory))
        job.record.output = destination
        write_json(destination / "parent.json", {"revision": book.revision, "requires_approval": True})
        snapshot = destination / "snapshot.json"
        write_json(
            snapshot,
            {
                "title": book.title,
                "separator": book.separator,
                "page_breaks": book.page_breaks,
                "source": book.source.name,
                "edited_pages": sorted(book.edited_pages),
                "pages": [p.to_dict() for p in book.pages],
            },
        )
        try:
            yield from job.run(worker_command("--export", snapshot))
            if job.stopped:
                raise InterruptedError("أوقف التصدير.")
            changed_names = {book.pages[i].name for i in book.dirty_pages}
            book.publish(destination.name)
            if changed_names:
                from .library import set_page_state

                for name in changed_names:
                    set_page_state(book.directory.name, name, "تحتاج مراجعة", book.revision)
            book.dirty_pages.clear()
            record_book(book, job)
            yield job.log
        finally:
            snapshot.unlink(missing_ok=True)


def export_snapshot(snapshot):
    from waraqa.book.page import Page

    data = json.loads(snapshot.read_text(encoding="utf-8"))
    directory = snapshot.parent.parent
    book = BookSession(
        directory,
        data["title"],
        data["page_breaks"],
        data["separator"],
        [Page.from_dict(p) for p in data["pages"]],
        directory / data["source"],
        edited_pages=set(data["edited_pages"]),
    )
    export_book(book, snapshot.parent)
