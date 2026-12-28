"""Render the current page and the sandboxed formatted book."""

import base64
import contextlib
import html
import io
import os
import re
import unicodedata
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

from web.config import ROLE_STYLE

from .book_manager import BookSession, page_image, read_json, source_image
from .exporter import standalone_html


def image_data(image) -> str:
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=88)
    return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def file_url(path):
    return "/gradio_api/file=" + quote(str(Path(path).resolve()).replace(os.sep, "/"), safe="/:")


def preview_url(book, page):
    # Existing preview files are reused. A corrupt preview is reconstructed from its source.
    from PIL import Image

    cached = book.previews / f"{page.name}-display.jpg"
    thumb = book.previews / f"{page.name}-thumb.jpg"

    def make_thumb(image):
        if not thumb.is_file():
            mini = image.copy()
            mini.thumbnail((120, 180))
            temp = thumb.with_suffix(f".{uuid4().hex}.jpg")
            mini.save(temp, quality=80)
            os.replace(temp, thumb)

    if cached.is_file():
        try:
            with Image.open(cached) as image:
                if not thumb.is_file():
                    make_thumb(image)
                else:
                    image.verify()
            return file_url(cached)
        except (OSError, ValueError):
            pass
    if (book.previews / f"{page.name}.jpg").is_file():
        image = page_image(book, page)
    else:
        image = source_image(page, preview=True)
        book.previews.mkdir(exist_ok=True)
    image.thumbnail((1800, 2200))
    temporary = cached.with_suffix(f".{uuid4().hex}.jpg")
    image.save(temporary, quality=88)
    os.replace(temporary, cached)
    make_thumb(image)
    return file_url(cached)


def reader_html(book: BookSession) -> str:
    from waraqa.book.export import format_page_separator

    page = book.pages[book.current]
    cursor = {}
    with contextlib.suppress(OSError, ValueError):
        cursor = read_json(book.directory / "library.json").get("cursors", {}).get(page.name, {})
    page_num = page.page_number or book.current + 1
    printed = page.printed_page
    separator = format_page_separator(book.separator, page_num, printed) if book.separator else ""
    heading = f"الصفحة {page_num} · {book.current + 1} / {len(book.pages)}"
    if printed:
        heading += f" · الترقيم المطبوع {printed}"
    image = preview_url(book, page)
    boxes, lines = [], []
    heading = f"{book.title}  ·  {heading}"
    image_input = book.source.suffix.lower() != ".pdf"
    order = list(dict.fromkeys([*page.order, *range(len(page.lines))]))
    confidence = []
    confidence_path = book.directory / "original.confidence" / f"{page.name}.json"
    with contextlib.suppress(OSError, ValueError, TypeError):
        if confidence_path.is_file():
            confidence = read_json(confidence_path)
        else:
            # Compatibility with the older line-reader and whole-book sidecars.
            confidence_path = book.directory / "original.confidence.json"
            if not confidence_path.is_file():
                confidence_path = book.original / "confidence.json"
            if confidence_path.is_file():
                confidence = read_json(confidence_path).get(page.name, [])
    confidence_by_line = {
        (tuple(record["box"]), record["text"]): record["score"]
        for record in confidence
        if record.get("box") and isinstance(record.get("score"), (float, int)) and 0 <= record["score"] <= 1
    }
    issues = []
    seen = set()
    for idx in order:
        line = page.lines[idx]
        role = str(line.role)
        label, color = ROLE_STYLE.get(role, ROLE_STYLE["other"])
        key = f"line-{idx}"
        flags = []
        if not line.text.strip():
            flags.append("سطر فارغ")
        if line.text.strip() and line.text.strip() in seen:
            flags.append("سطر متكرر محتمل")
        seen.add(line.text.strip())
        if re.search(r"\b(\w+)\s+\1\b", line.text):
            flags.append("كلمة متكررة")
        if re.search(r"\s{2,}", line.text):
            flags.append("فراغات متكررة")
        if "�" in line.text or any(unicodedata.category(ch) == "Co" for ch in line.text):
            flags.append("رمز غير معروف")
        score = confidence_by_line.get((tuple(line.box), line.text))
        if score is None and idx < len(confidence):
            record = confidence[idx]
            if "box" not in record and line.text == record.get("text"):
                score = record.get("score")
        conf_attr = ""
        if isinstance(score, (int, float)) and 0 <= score <= 1:
            conf_attr = f' data-confidence="{score:.6f}"'
            label += f" · متوسط احتمالات الحروف {score:.1%}"
            if score < 0.75:
                conf_attr += ' data-low-confidence="1"'
        if flags:
            issues.append((key, "، ".join(flags)))
            label += " · " + "، ".join(flags)
        issue = " ws-issue" if flags else ""
        x0, y0, x1, y1 = line.box
        position = (
            f"left:{100 * x0 / page.width:.4f}%;top:{100 * y0 / page.height:.4f}%;"
            f"width:{100 * (x1 - x0) / page.width:.4f}%;height:{100 * (y1 - y0) / page.height:.4f}%"
        )
        if x1 > x0 and y1 > y0:
            boxes.append(
                f'<button type="button" class="ws-box" data-link="{key}" aria-label="{html.escape(label)}" '
                f'title="{html.escape(label)}" style="{position};--role:{color}"></button>'
            )
        separate = image_input or role not in ("body", "matn", "sharh") or line.start
        if separate and lines and lines[-1] != "<br>":
            lines.append("<br>")
        lines.append(
            f'<span class="ws-line ws-edit ws-{role}{issue}" data-link="{key}"{conf_attr} style="--role:{color}" '
            f'tabindex="0" data-edit="{key}" title="{html.escape(label)}" spellcheck="false">'
            f"{html.escape(line.text)}</span> "
        )
        if role not in ("body", "matn", "sharh"):
            lines.append("<br>")
    for asset_idx, asset in enumerate(page.assets):
        if asset.label != "table" or not asset.cells:
            continue
        rows = []
        for row_idx, row in enumerate(asset.cells):
            cells = [
                f'<td class="ws-edit" data-edit="cell-{asset_idx}-{row_idx}-{col_idx}" '
                f'contenteditable="plaintext-only" spellcheck="false">{html.escape(cell)}</td>'
                for col_idx, cell in enumerate(row)
            ]
            rows.append("<tr>" + "".join(cells) + "</tr>")
        lines.append(
            '<p class="ws-table-label">خلايا الجدول القابلة للتحرير</p><table class="ws-table">'
            + "".join(rows)
            + "</table>"
        )
    legend = "".join(
        f'<span><i style="background:{color}"></i>{label}</span>'
        for label, color in (
            ROLE_STYLE[k] for k in ("header", "heading", "matn", "sharh", "footnote", "poetry", "table")
        )
    )
    quality = '<details class="v2-quality"><summary>مواضع تستحق المراجعة (' + str(len(issues)) + ")</summary>"
    quality += "".join(
        f'<button type="button" data-link="{key}">{html.escape(label)}</button>' for key, label in issues
    )
    if not confidence:
        quality += "<p>لا تتوفر درجات ثقة محفوظة لهذه الصفحة.</p>"
    else:
        quality += (
            '<label>حد الثقة <input type="range" data-confidence-limit min="0" max="100" value="75" step="5">'
            "<output data-confidence-output>75%</output></label>"
            '<span data-low-confidence-count aria-live="polite"></span><div data-low-confidence-list></div>'
        )
    if not page.lines:
        quality += "<p>الصفحة لا تحتوي أسطراً مستخرجة.</p>"
    quality += "</details>"
    thumbs = ['<nav class="v2-pages" aria-label="الصفحات القريبة">']
    for i in range(max(0, book.current - 4), min(len(book.pages), book.current + 5)):
        name = book.pages.paths[i].stem if hasattr(book.pages, "paths") else book.pages[i].name
        thumb = book.previews / f"{name}-thumb.jpg"
        pic = f'<img loading="lazy" src="{html.escape(file_url(thumb), quote=True)}" alt="">' if thumb.is_file() else ""
        selected = 'aria-current="page"' if i == book.current else ""
        thumbs.append(f'<button type="button" data-page-index="{i}" {selected}>{pic}<span>{i + 1}</span></button>')
    thumbs.append("</nav>")
    return (
        f'<div class="ws-editor" dir="rtl" data-dirty="{int(book.dirty)}" data-page="{html.escape(page.name)}" '
        f'data-session="{html.escape(book.directory.name)}" data-revision="{html.escape(book.revision)}" '
        f'data-cursor-line="{html.escape(cursor.get("line", ""), quote=True)}" '
        f'data-cursor-offset="{int(cursor.get("offset", 0))}">'
        f'<div class="ws-page-title">{html.escape(heading)}</div>{"".join(thumbs)}'
        '<div class="ws-tools v2-editor-tools">'
        '<button type="button" data-editor-action="undo">تراجع</button>'
        '<button type="button" data-editor-action="redo">إعادة</button>'
        '<button type="button" data-editor-action="both">عرض مزدوج</button>'
        '<button type="button" data-editor-action="image">الصورة</button>'
        '<button type="button" data-editor-action="text">النص</button>'
        '<button type="button" data-editor-action="fit">ملاءمة</button>'
        '<button type="button" data-editor-action="rotate">تدوير</button>'
        '<button type="button" data-editor-action="crop">قصاصة السطر</button>'
        '<button type="button" data-editor-action="fullscreen">ملء الشاشة</button>'
        '<button type="button" data-editor-action="next-issue">الموضع التالي</button>'
        '<input type="search" data-find placeholder="بحث في الصفحة" aria-label="بحث في الصفحة">'
        '<button type="button" data-editor-action="find">بحث</button>'
        '<input data-replace placeholder="النص البديل" aria-label="النص البديل">'
        '<button type="button" data-editor-action="replace">استبدال</button>'
        '<span data-find-result aria-live="polite"></span></div>'
        '<div class="ws-tools"><label><input type="checkbox" data-control="boxes" checked> إظهار المربعات</label>'
        '<label><input type="checkbox" data-control="sync"> مزامنة التمرير</label>'
        '<label>عرض الصورة <input type="range" data-control="split" min="30" max="70" step="5" value="50"></label>'
        '<label>الشفافية <input type="range" data-control="opacity" min="0" max="95" value="85"></label>'
        '<label>التكبير <input type="range" data-control="zoom" min="70" max="240" step="10" value="100">'
        "<output>100%</output></label></div>"
        f'<div class="ws-legend">{legend}</div>{quality}<div class="ws-panes">'
        '<section class="ws-pane"><h3>الصفحة الأصلية</h3><div class="ws-scroll">'
        f'<div class="ws-image"><img src="{image}" alt="الصفحة الأصلية"/>{"".join(boxes)}</div>'
        '</div><canvas class="v2-line-crop" hidden aria-label="قصاصة السطر"></canvas></section>'
        '<section class="ws-pane"><h3>النص المستخرج · انقر مرتين لتحرير سطر</h3>'
        f'<div class="ws-scroll ws-text"><div class="ws-separator">{html.escape(separator)}</div>'
        f"{''.join(lines) or '<p>لم يتم العثور على نص في هذه الصفحة.</p>'}</div></section></div></div>"
    )


def formatted_view(path: Path) -> str:
    return (
        f'<iframe title="الكتاب المنسّق" class="ws-book" sandbox '
        f'srcdoc="{html.escape(standalone_html(path), quote=True)}"></iframe>'
    )
