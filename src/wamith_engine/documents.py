"""Local text and office document readers. Archive members are read in memory."""

import csv
import io
import posixpath
import re
from pathlib import Path
from zipfile import ZipFile

from lxml import etree, html

TEXT = {".txt", ".md", ".markdown", ".csv", ".html", ".htm", ".xml", ".json", ".log", ".rst", ".tsv"}
OFFICE = {".docx", ".xlsx", ".pptx", ".epub"}
IMAGES = {".jpeg", ".jpg", ".png", ".webp", ".tiff", ".tif"}
MIME = {
    "application/pdf": ".pdf",
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
    "image/tiff": ".tiff",
    "text/plain": ".txt",
    "text/markdown": ".md",
    "text/csv": ".csv",
    "text/html": ".html",
    "application/epub+zip": ".epub",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": ".pptx",
}


class InvalidDocument(ValueError):
    def __init__(self, message="تعذر قراءة الملف. تحقق من سلامته وصيغته.", status=422):
        super().__init__(message)
        self.status = status


def identify(path, filename, content_type):
    suffix = Path(filename).suffix.lower()
    declared = MIME.get(content_type.split(";")[0].strip().lower())
    if not suffix:
        suffix = declared
    with path.open("rb") as handle:
        magic = handle.read(1024)
    if b"%PDF-" in magic[:1024]:
        actual = ".pdf"
    elif magic.startswith(b"PK"):
        with ZipFile(path) as z:
            names = set(z.namelist())
            actual = next(
                (
                    ext
                    for name, ext in {
                        "word/document.xml": ".docx",
                        "xl/workbook.xml": ".xlsx",
                        "ppt/presentation.xml": ".pptx",
                        "META-INF/container.xml": ".epub",
                    }.items()
                    if name in names
                ),
                None,
            )
    elif magic.startswith((b"\x89PNG", b"\xff\xd8", b"II*\x00", b"MM\x00*", b"RIFF")):
        from PIL import Image

        with Image.open(path) as image:
            actual = {"PNG": ".png", "JPEG": ".jpg", "TIFF": ".tiff", "WEBP": ".webp"}.get(image.format)
    elif suffix in TEXT:
        actual = suffix
    else:
        actual = None
    aliases = {".jpeg": ".jpg", ".tif": ".tiff", ".htm": ".html", ".markdown": ".md"}
    if not actual or (suffix and aliases.get(suffix, suffix) != aliases.get(actual, actual)):
        raise InvalidDocument("صيغة غير مدعومة أو امتداد الملف لا يطابق محتواه.", 415)
    if declared and aliases.get(declared, declared) != aliases.get(actual, actual) and declared != ".txt":
        raise InvalidDocument("نوع المحتوى لا يطابق الملف.", 415)
    return actual


def table(rows, markdown):
    if not rows:
        return ""
    width = max(map(len, rows))
    if width > 1024 or width * len(rows) > 1_000_000:
        raise InvalidDocument("الجدول يتجاوز حدود المعالجة.", 413)
    if not markdown:
        return "\n".join("\t".join(row) for row in rows)
    lines = []
    for row in rows:
        cells = [str(value).replace("|", r"\|").replace("\n", " ") for value in row]
        lines.append("| " + " | ".join(cells + [""] * (width - len(cells))) + " |")
    lines.insert(1, "| " + " | ".join(["---"] * width) + " |")
    return "\n".join(lines)


def heading(text, level, markdown):
    return ("#" * level + " " if markdown else "") + text


def html_text(raw, markdown):
    root = html.fromstring(raw, parser=html.HTMLParser(no_network=True, encoding="utf-8"))
    for node in root.xpath("//script|//style|//noscript|//head|//iframe|//object|//template"):
        node.drop_tree()
    for node in root.xpath("//table"):
        rows = [[" ".join(c.itertext()).strip() for c in row.xpath("./th|./td")] for row in node.xpath(".//tr")]
        node.clear(keep_tail=True)
        node.text = "\n\n" + table(rows, markdown) + "\n\n"
    for node in root.xpath("//h1|//h2|//h3|//h4|//h5|//h6|//p|//li|//br|//div|//section|//article"):
        prefix = "#" * int(node.tag[1]) + " " if markdown and node.tag.startswith("h") else ""
        node.text = "\n\n" + prefix + (node.text or "")
        node.tail = "\n" + (node.tail or "")
    return re.sub(r"\n{3,}", "\n\n", root.text_content()).strip()


def text_document(path, ext, markdown):
    data = path.read_bytes()
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = data.decode("utf-16")
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1256")
    if "\x00" in text or any(ord(c) < 32 and c not in "\r\n\t" for c in text):
        raise InvalidDocument("الملف يحتوي بيانات ثنائية غير نصية.")
    if ext in (".csv", ".tsv"):
        reader = csv.reader(io.StringIO(text), delimiter="\t" if ext == ".tsv" else ",")
        return table(list(reader), markdown)
    if ext in (".html", ".htm"):
        return html_text(text, markdown)
    return text.strip()


def xml(archive, name):
    return etree.fromstring(
        archive.read(name),
        parser=etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False),
    )


def word_text(archive, markdown):
    root = xml(archive, "word/document.xml")
    parts = []
    for node in root.find("{*}body"):
        kind = etree.QName(node).localname
        if kind == "p":
            value = "".join(t.text or "" for t in node.iter("{*}t"))
            style = node.find("{*}pPr/{*}pStyle")
            if style is not None:
                match = re.search(r"heading\s*([1-6])", " ".join(style.attrib.values()), re.I)
                if match:
                    value = heading(value, int(match[1]), markdown)
            parts.append(value)
        elif kind == "tbl":
            rows = [
                [
                    " ".join("".join(t.text or "" for t in p.iter("{*}t")) for p in cell.findall("{*}p"))
                    for cell in row.findall("{*}tc")
                ]
                for row in node.findall("{*}tr")
            ]
            parts.append(table(rows, markdown))
    if "word/footnotes.xml" in archive.namelist():
        for note in xml(archive, "word/footnotes.xml").findall("{*}footnote"):
            note_text = "".join(t.text or "" for t in note.iter("{*}t")).strip()
            if note_text:
                parts.append(("> " if markdown else "") + note_text)
    return "\n\n".join(parts)


def relationships(archive, directory, name):
    rels = xml(archive, f"{directory}/_rels/{name}.rels")
    return {
        r.get("Id"): posixpath.normpath(posixpath.join(directory, r.get("Target", ""))).lstrip("/")
        for r in rels
        if r.get("TargetMode") != "External"
    }


def relation_id(node):
    return next((v for k, v in node.attrib.items() if k.endswith("}id")), None)


def workbook(archive, markdown):
    strings = []
    if "xl/sharedStrings.xml" in archive.namelist():
        strings = ["".join(t.text or "" for t in item.iter("{*}t")) for item in xml(archive, "xl/sharedStrings.xml")]
    paths = relationships(archive, "xl", "workbook.xml")
    for sheet in xml(archive, "xl/workbook.xml").iter("{*}sheet"):
        rows = []
        for row in xml(archive, paths[relation_id(sheet)]).iter("{*}row"):
            cells = []
            for cell in row.findall("{*}c"):
                letters = re.match(r"[A-Z]+", cell.get("r", ""))
                col = 0
                for letter in letters.group() if letters else "":
                    col = 26 * col + ord(letter) - 64
                if col > 1024:
                    raise InvalidDocument("عدد الأعمدة أكبر من الحد المسموح.", 413)
                cells.extend([""] * max(0, col - 1 - len(cells)))
                value = cell.findtext("{*}v", "")
                if cell.get("t") == "s":
                    value = strings[int(value)]
                elif cell.get("t") == "inlineStr":
                    value = "".join(t.text or "" for t in cell.iter("{*}t"))
                elif not value and cell.find("{*}f") is not None:
                    value = "=" + cell.findtext("{*}f", "")
                cells.append(value)
            if any(cells):
                rows.append(cells)
        if rows:
            yield heading(sheet.get("name", ""), 1, markdown) + "\n\n" + table(rows, markdown)
        else:
            yield ""


def slides(archive, markdown):
    paths = relationships(archive, "ppt", "presentation.xml")
    for slide in xml(archive, "ppt/presentation.xml").iter("{*}sldId"):
        tree = xml(archive, paths[relation_id(slide)])
        parts = []
        for shape in tree.iter():
            kind = etree.QName(shape).localname
            if kind == "sp":
                lines = ["".join(t.text or "" for t in p.iter("{*}t")) for p in shape.iter("{*}p")]
                text = "\n".join(lines).strip()
                if text and shape.xpath(".//*[local-name()='ph' and (@type='title' or @type='ctrTitle')]"):
                    text = heading(text, 1, markdown)
                parts.append(text)
            elif kind == "tbl":
                rows = [
                    ["".join(t.text or "" for t in cell.iter("{*}t")) for cell in row.findall("{*}tc")]
                    for row in shape.findall("{*}tr")
                ]
                parts.append(table(rows, markdown))
        yield "\n\n".join(parts)


def epub(archive, markdown):
    package_name = xml(archive, "META-INF/container.xml").find(".//{*}rootfile").get("full-path")
    package = xml(archive, package_name)
    manifest = {x.get("id"): x.get("href") for x in package.iter("{*}item")}
    for item in package.iter("{*}itemref"):
        href = manifest[item.get("idref")].split("#")[0]
        name = posixpath.normpath(posixpath.join(posixpath.dirname(package_name), href))
        yield html_text(archive.read(name), markdown)


def documents(path, ext, markdown):
    if ext in TEXT:
        yield text_document(path, ext, markdown)
        return
    with ZipFile(path) as archive:
        members = archive.infolist()
        if len(members) > 5000 or sum(i.file_size for i in members) > 128 * 1024**2:
            raise InvalidDocument("الأرشيف يتجاوز حدود فك الضغط.", 413)
        if any(i.flag_bits & 1 for i in members):
            raise InvalidDocument("الملف مشفر. استخدم نسخة غير محمية بكلمة مرور.")
        if ext == ".docx":
            yield word_text(archive, markdown)
        else:
            yield from {".xlsx": workbook, ".pptx": slides, ".epub": epub}[ext](archive, markdown)
