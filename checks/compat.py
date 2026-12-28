"""Installed legacy entry points and export semantics with synthetic inputs only."""

import sys, subprocess as sp, os
from pathlib import Path
import cli_cases
import web
import httpx

out = Path("/results")
main = str(Path(web.__file__).with_name("main.py"))
legacy = str(Path(web.__file__).with_name("waraqa_studio.py"))
cli_cases.run()


def dispatch(script, *args):
    sp.run([sys.executable, script, *args], check=True, timeout=90)


for i, entry in enumerate([main, legacy]):
    dispatch(
        entry,
        "--read-line",
        str(out / "line.png"),
        str(out / f"worker-{i}"),
        "--no-crop",
        "--no-split",
    )
assert (out / "worker-0/confidence.json").read_bytes() == (
    out / "worker-1/confidence.json"
).read_bytes()
dispatch(main, "--extract-native", "/samples/hybrid.pdf", str(out / "native"), "1")
assert (out / "native/pages/p0001.json").is_file()
from pathlib import Path
import json, hashlib, zipfile, csv
from xml.etree import ElementTree
import pymupdf
from web.core.history import initialize
from web.core.ocr_engine import convert_ocr, open_book
from web.core.book_manager import page_image, write_json
from web.core.selection_export import export_selection
from web import config
from web.api.evaluate import clean
from web.core.visual_renderer import reader_html


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


initialize()
src = Path("/samples/arabic.png")
out = Path("/results")
for log, book in convert_ocr(
    str(src), "", 1, "v1", "", False, "تجربة وميض 123", "ص {page}", whole_page=True
):
    pass
if book is None:
    raise RuntimeError(log[-700:])
b = open_book(book.directory.name, restore_drafts=False)
p = b.pages[0]
assert sha(b.source) == sha(src) and p.lines
assert page_image(b, p).width > 0
assert "ws-line" in reader_html(b)
assert list((b.directory / "original.confidence").glob("*.json"))
dst = out / "formats"
dst.mkdir()
snapshot = dst / "options.json"
write_json(
    snapshot,
    dict(
        mode="original",
        book=b.directory.name,
        pages="1",
        breaks=False,
        images=True,
        format={"font": "Cairo", "size": 16, "margin": 15},
    ),
)
dispatch(legacy, "--export-selection", str(snapshot))
truth = clean(
    " ".join(
        json.loads(Path("/samples/truth.json").read_text())["arabic.png"][0]["lines"]
    )
)
checks = {}
for name in [*config.ARTIFACTS, "book.hocr", "book.csv", "book.json", "book.alto.xml"]:
    path = dst / name
    assert path.stat().st_size > 0, name
    if name.endswith((".epub", ".docx")):
        with zipfile.ZipFile(path) as z:
            assert z.testzip() is None
            if name.endswith(".epub"):
                assert "OEBPS/fonts/studio.ttf" in z.namelist()
            else:
                ElementTree.fromstring(z.read("word/document.xml"))
    elif name.endswith(".pdf"):
        with pymupdf.open(path) as d:
            assert len(d) == 1 and d[0].get_text().strip()
    elif name.endswith(".csv"):
        assert (
            len(list(csv.reader(path.open(encoding="utf-8-sig")))) == len(p.order) + 1
        )
    elif name.endswith(".json"):
        assert json.loads(path.read_text())[0]["order"] == p.order
    elif name.endswith(".jsonl"):
        assert all(json.loads(l) for l in path.read_text().splitlines())
    elif name.endswith(".xml"):
        ElementTree.parse(path)
    elif name.endswith(".hocr"):
        assert "ocr_line" in path.read_text()
    elif name.endswith(".html"):
        assert "<html" in path.read_text().lower()
    else:
        assert clean(path.read_text())
    checks[name] = {"sha256": sha(path), "bytes": path.stat().st_size}
res = {
    "artifacts": checks,
    "exact_clean": truth == clean((dst / "book.txt").read_text()),
    "nlines": len(p.lines),
    "order": p.order,
    "source_sha256": sha(src),
    "confidence": json.loads(
        next((b.directory / "original.confidence").glob("*.json")).read_text()
    ),
}
write_json(out / "book.json", res)
print("PASS exports", len(checks), len(p.lines))
ref = json.loads(Path("/reference/studio/book.json").read_text())
for key in ["confidence", "nlines", "order", "source_sha256"]:
    assert res[key] == ref[key]
assert set(checks) == set(ref["artifacts"])
assert (dst / "book.txt").read_text().strip().splitlines() == [
    "ص 1",
    *json.loads(Path("/samples/truth.json").read_text())["arabic.png"][0]["lines"],
]
assert [
    row[-1]
    for row in list(csv.reader((dst / "book.csv").open(encoding="utf-8-sig")))[1:]
] == [p.lines[i].text for i in p.order]
folder = b.directory / "test-worker"
folder.mkdir()
snapshot = folder / "snapshot.json"
write_json(
    snapshot,
    dict(
        title=b.title,
        page_breaks=b.page_breaks,
        separator=b.separator,
        pages=[p.to_dict()],
        source=b.source.name,
        edited_pages=[],
    ),
)
dispatch(main, "--export", str(snapshot))
assert (folder / "book.txt").read_bytes() == (dst / "book.txt").read_bytes()
# Compatibility for older books without detailed JSON page files.
from web.core.ocr_engine import load_book

backup = out / "fallback"
backup.mkdir()
import shutil

shutil.copytree(b.original, backup / "original", ignore=shutil.ignore_patterns("pages"))
shutil.copy2(b.source, backup / b.source.name)
fallback = load_book(
    backup, b.title, b.page_breaks, b.separator, backup / b.source.name
)
assert fallback.pages[0].lines
from web.api import configuration
from web.core import library

library.modify(b.directory.name, approved=[p.name])
from web.core.selection_export import selected_book

assert (
    len(
        selected_book(
            dict(
                book=b.directory.name,
                mode="approved",
                breaks=True,
                pages="1",
                images=False,
            )
        ).pages
    )
    == 1
)
assert all(
    Path(m.__file__).is_relative_to("/venv") for m in [web, config, configuration]
)
service = [sys.executable, "-I", "-m", "wamith_engine.service"]
sp.run(service + ["start", "classic"], check=True)
try:
    assert httpx.get("http://127.0.0.1:7861/config", trust_env=False).json()[
        "components"
    ]
finally:
    sp.run(service + ["stop", "classic"], check=True)
from web.app import process_image

html, _, status, view = process_image(
    str(out / "line.png"),
    False,
    True,
    True,
    False,
    True,
    True,
    "#ff0000",
    "#00ff00",
    0.5,
)
assert view["lines"] and html and "123" in view["lines"][0]["text"]
write_json(
    out / "compat.json",
    dict(
        legacy_worker=True,
        main_worker=True,
        confidence=True,
        native=True,
        classic=True,
        formats=len(checks),
        approved=True,
        fallback=True,
        cli_equal=True,
    ),
)
