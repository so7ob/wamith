"""Apply optional typography to new export artifacts without changing saved revisions."""

import base64
import os
import re
from pathlib import Path
from uuid import uuid4
from zipfile import ZipFile

from web import config

FONT_FILES = {
    "Amiri": "Amiri-Regular.ttf",
    "Cairo": "Cairo.ttf",
    "Noto Naskh Arabic": "NotoNaskhArabic.ttf",
    "Scheherazade New": "ScheherazadeNew-Regular.ttf",
    "Lateef": "Lateef-Regular.ttf",
    "Arial": None,
    "Times New Roman": None,
}


def validate_format(font, size, margin):
    if font not in FONT_FILES:
        raise ValueError("اختر خطاً من القائمة.")
    size, margin = float(size), float(margin)
    if not 8 <= size <= 30 or not 5 <= margin <= 35:
        raise ValueError("حجم الخط بين 8 و30 نقطة، والهوامش بين 5 و35 مم.")
    return font, size, margin


def font_file(font):
    name = FONT_FILES[font]
    path = config.FONTS_DIR / name if name else None
    return path if path and path.is_file() else None


def print_css(font, size, margin, url=None):
    face = f"@font-face{{font-family:'{font}';src:url('{url}') format('truetype');}}" if url else ""
    return (
        face + f"body{{font-family:'{font}',serif!important;font-size:{size:g}pt!important;"
        f"margin:{margin:g}mm!important;max-width:none!important;}}"
        f"@page{{margin:{margin:g}mm;}}"
    )


def style_html(document, options):
    if not options:
        return document
    font, size, margin = validate_format(options["font"], options["size"], options["margin"])
    path = font_file(font)
    url = "data:font/ttf;base64," + base64.b64encode(path.read_bytes()).decode("ascii") if path else None
    css = print_css(font, size, margin, url)
    return document.replace("</head>", f"<style>{css}</style></head>", 1)


def rewrite_archive(path, transform, additions=None):
    temp = path.with_suffix(f".{uuid4().hex}.tmp")
    try:
        with ZipFile(path) as old, ZipFile(temp, "w") as new:
            for item in old.infolist():
                new.writestr(item, transform(item.filename, old.read(item.filename)))
            for name, content in (additions or {}).items():
                new.writestr(name, content)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def style_docx(dest, font, size, margin):
    twips = str(round(margin * 1440 / 25.4))

    def update(name, payload):
        if name not in ("word/document.xml", "word/styles.xml"):
            return payload
        xml = payload.decode("utf-8")
        xml = re.sub(
            r"<w:rFonts\b[^>]*/>",
            lambda m: re.sub(r'(w:(?:ascii|hAnsi|cs|eastAsia)=")[^"]*(")', lambda a: a[1] + font + a[2], m[0]),
            xml,
        )
        if name == "word/styles.xml":
            # Scale relative heading and footnote sizes while setting the body size in points.
            xml = re.sub(
                r'(<w:sz(?:Cs)? w:val=")(\d+)("/>)',
                lambda m: m[1] + str(max(2, round(int(m[2]) * size / 16))) + m[3],
                xml,
            )
            xml = re.sub(
                r"<w:rPrDefault>.*?</w:rPrDefault>",
                lambda m: re.sub(r'(<w:sz(?:Cs)? w:val=")\d+("/>)', lambda a: a[1] + str(round(2 * size)) + a[2], m[0]),
                xml,
                flags=re.S,
            )
        else:
            xml = re.sub(
                r"<w:pgMar\b[^>]*/>",
                lambda m: re.sub(r'(w:(?:top|bottom|left|right)=")\d+(")', lambda a: a[1] + twips + a[2], m[0]),
                xml,
            )
        return xml.encode("utf-8")

    rewrite_archive(dest / "book.docx", update)


def style_epub(dest, font, size, margin):
    path = font_file(font)
    url = "fonts/studio.ttf" if path else None
    css = print_css(font, size, margin, url)

    def update(name, payload):
        if name.endswith("/style.css"):
            return payload + ("\n" + css).encode("utf-8")
        if path and name.endswith("/content.opf"):
            manifest = b'<item id="studio-font" href="fonts/studio.ttf" media-type="font/ttf"/></manifest>'
            return payload.replace(b"</manifest>", manifest, 1)
        return payload

    rewrite_archive(dest / "book.epub", update, {"OEBPS/fonts/studio.ttf": path.read_bytes()} if path else None)


def apply_format(dest: Path, options):
    if not options:
        return
    font, size, margin = validate_format(options["font"], options["size"], options["margin"])
    path = dest / "book.html"
    path.write_text(style_html(path.read_text(encoding="utf-8"), options), encoding="utf-8")
    style_docx(dest, font, size, margin)
    style_epub(dest, font, size, margin)
