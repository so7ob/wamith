"""Export immutable selected pages and interoperable text/geometry formats."""

import csv
import html
import json
from xml.etree import ElementTree as ET

from .book_manager import read_json
from .exporter import export_book
from .importer import page_selection
from .library import metadata


def write_geometry(book, dest):
    pages = list(book.pages)
    (dest / "book.json").write_text(json.dumps([p.to_dict() for p in pages], ensure_ascii=False), encoding="utf8")
    with (dest / "book.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        out = csv.writer(stream)
        out.writerow(["page", "line", "x0", "y0", "x1", "y1", "text"])
        for i, page in enumerate(pages, 1):
            for j in page.order:
                line = page.lines[j]
                out.writerow([page.page_number or i, j, *line.box, line.text])
    ns = "http://www.loc.gov/standards/alto/ns-v4#"
    ET.register_namespace("", ns)

    def element(tag):
        return f"{{{ns}}}{tag}"

    alto = ET.Element(element("alto"))
    layout = ET.SubElement(alto, element("Layout"))
    hocr = ['<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8"></head><body>']
    for i, page in enumerate(pages, 1):
        p = ET.SubElement(
            layout,
            element("Page"),
            ID=f"p{i}",
            PHYSICAL_IMG_NR=str(page.page_number or i),
            WIDTH=str(page.width),
            HEIGHT=str(page.height),
        )
        space = ET.SubElement(
            p, element("PrintSpace"), HPOS="0", VPOS="0", WIDTH=str(page.width), HEIGHT=str(page.height)
        )
        block = ET.SubElement(
            space, element("TextBlock"), ID=f"b{i}", HPOS="0", VPOS="0", WIDTH=str(page.width), HEIGHT=str(page.height)
        )
        hocr.append(f'<div class="ocr_page" id="p{i}" title="bbox 0 0 {page.width} {page.height}">')
        for j in page.order:
            line = page.lines[j]
            x, y, u, v = line.box
            bounds = {"HPOS": str(x), "VPOS": str(y), "WIDTH": str(max(0, u - x)), "HEIGHT": str(max(0, v - y))}
            ln = ET.SubElement(block, element("TextLine"), ID=f"p{i}l{j}", **bounds)
            # Line-sized String preserves actual geometry without inventing word boxes.
            ET.SubElement(ln, element("String"), CONTENT=line.text, **bounds)
            hocr.append(
                f'<span class="ocr_line" id="p{i}l{j}" title="bbox {x} {y} {u} {v}">{html.escape(line.text)}</span><br>'
            )
        hocr.append("</div>")
    ET.ElementTree(alto).write(dest / "book.alto.xml", encoding="utf-8", xml_declaration=True)
    (dest / "book.hocr").write_text("".join(hocr) + "</body></html>", encoding="utf8")


def selected_book(data, preview=False):
    from .ocr_engine import open_book

    book = open_book(
        data["book"], restore_drafts=False, revision_override="exports" if data["mode"] == "original" else None
    )
    indices = [n - 1 for n in page_selection(data.get("pages", ""), len(book.pages))]
    if data["mode"] == "approved":
        approved = set(metadata(book.directory.name)["approved"])
        indices = [
            i
            for i in indices
            if (book.pages.paths[i].stem if hasattr(book.pages, "paths") else book.pages[i].name) in approved
        ]
    if not indices:
        raise ValueError("لا توجد صفحات مطابقة للتصدير.")
    if preview:
        indices = indices[:1]
    book.pages = [book.pages[i] for i in indices]
    book.edited_pages = {j for j, i in enumerate(indices) if i in book.edited_pages}
    book.page_breaks = bool(data["breaks"])
    if not data.get("images", True):
        from waraqa.book.roles import Role

        for page in book.pages:
            page.assets = [asset for asset in page.assets if asset.label == "table"]
            for line in page.lines:
                if line.role == Role.FIGURE_TEXT:
                    line.role = Role.BODY
    return book


def preview_selection(data):
    import re
    from urllib.parse import unquote

    from waraqa.book.render import BookRenderer, html_document

    from .export_format import style_html
    from .visual_renderer import file_url

    book = selected_book(data, preview=True)
    document = html_document(book.title, BookRenderer(page_breaks=book.page_breaks).render([book.pages[0]])[0])

    def asset(match):
        path = (book.original / unquote(match[1])).resolve()
        return (
            f'src="{html.escape(file_url(path), quote=True)}"'
            if path.is_relative_to(book.original.resolve()) and path.is_file()
            else match[0]
        )

    document = re.sub(r'src="(assets/[^"]+)"', asset, document)
    document = style_html(document, data.get("format"))
    return (
        '<iframe title="معاينة أول صفحة من التصدير" sandbox class="ws-book" '
        f'srcdoc="{html.escape(document, quote=True)}"></iframe>'
    )


def export_selection(snapshot):
    from .export_format import apply_format

    data = read_json(snapshot)
    book = selected_book(data)
    export_book(book, snapshot.parent)
    apply_format(snapshot.parent, data.get("format"))
    write_geometry(book, snapshot.parent)
