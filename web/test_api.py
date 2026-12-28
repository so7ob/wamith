"""Offline HTTP contract and extraction regression tests using a private workspace."""

import io
import time
from urllib.parse import quote
from zipfile import ZipFile

import pymupdf
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from web import config
from web.api import configuration, jobs, server
from web.api.configuration import Options, issue_key, revoke_key
from web.core import book_manager, ocr_engine
from web.core.runner import ProcessManager


@pytest.fixture
def api(tmp_path, monkeypatch):
    for module in (jobs, server, configuration):
        monkeypatch.setattr(module, "PRIVATE", tmp_path)
    monkeypatch.setattr(server, "TEMP", tmp_path / "uploads")
    monkeypatch.setattr(configuration, "KEY_FILE", tmp_path / "credential.json")
    monkeypatch.setattr(configuration, "OPTIONS_FILE", tmp_path / "options.json")
    monkeypatch.setattr(configuration, "RESOURCE_LOCK", tmp_path / "compute.lock")
    key = issue_key()
    with TestClient(server.app, headers={"Authorization": "Bearer " + key}) as client:
        yield client
    assert not list(server.TEMP.iterdir())
    if configuration.KEY_FILE.exists():
        assert key not in configuration.KEY_FILE.read_text()


def put(client, name, data, mime="application/octet-stream"):
    return client.put("/process", content=data, headers={"X-Filename": quote(name), "Content-Type": mime})


def test_auth_rotation_and_private_logging(api):
    data = "مُحتوى خاص 123".encode()
    assert api.put("/process", content=data, headers={"Authorization": ""}).status_code == 401
    response = put(api, "مستند عربي.txt", data, "text/plain")
    assert response.status_code == 200
    assert response.json()[0]["page_content"] == data.decode()
    assert response.json()[0]["metadata"]["file_name"] == "مستند عربي.txt"
    assert data not in (configuration.PRIVATE / "stats.sqlite3").read_bytes()
    new = issue_key()
    assert put(api, "a.txt", data).status_code == 401
    api.headers["Authorization"] = "Bearer " + new
    assert api.get("/v1/stats").json()["succeeded"] == 1
    revoke_key()
    assert api.get("/v1/models").status_code == 401


@pytest.fixture(scope="module")
def sample_image(tmp_path_factory):
    from web.api.evaluate import make_sample

    root = tmp_path_factory.mktemp("arabic")
    make_sample(root)
    return root / "arabic-03.png"


def test_mixed_pdf_and_numbered_blank_page(api, sample_image):
    with pymupdf.open() as doc:
        doc.new_page().insert_text((50, 80), "Document 123")
        doc.new_page()
        page = doc.new_page()
        page.insert_image(page.rect, filename=str(sample_image))
        result = put(api, "mixed.pdf", doc.tobytes(), "application/pdf")
    assert result.status_code == 200, result.text
    docs = result.json()
    assert [d["metadata"]["page_label"] for d in docs] == [1, 3]
    assert [d["metadata"]["extraction_method"] for d in docs] == ["native", "ocr"]
    assert "المبيعات" in docs[1]["page_content"]
    assert docs[0]["page_content"] == "Document 123"
    assert "mean_line_confidence" not in docs[0]["metadata"]


def test_pdf_errors_limits_and_mime(api):
    assert put(api, "bad.pdf", b"%PDF-1.7 broken").status_code == 422
    assert put(api, "bad.txt", b"binary\0").status_code == 422
    assert put(api, "bad.pdf", b"fake").status_code == 415
    assert put(api, "bad.txt", b"").status_code == 400
    with pymupdf.open() as doc:
        doc.new_page()
        assert put(api, "blank.pdf", doc.tobytes()).status_code == 422
        doc.new_page()
        encrypted = doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="pw")
        assert "مشفر" in put(api, "locked.pdf", encrypted).json()["detail"]
        configuration.save_options(Options(max_mb=1, max_pages=1))
        assert put(api, "big.pdf", doc.tobytes()).status_code == 413
    assert put(api, "big.txt", b"a" * (1024**2 + 1)).status_code == 413


def test_jobs_and_compute_lock(api):
    with ProcessManager():
        started = api.post("/v1/jobs", files={"file": ("a.txt", "مرحبًا".encode(), "text/plain")})
        assert started.status_code == 202
        url = "/v1/jobs/" + started.json()["id"]
        assert api.get(url).json()["status"] == "queued"
        assert api.delete(url).status_code == 200
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and api.get(url).json()["status"] != "cancelled":
        time.sleep(0.05)
    assert api.get(url).json()["status"] == "cancelled"
    started = api.post("/v1/jobs", files={"file": ("a.txt", "مرحبًا".encode(), "text/plain")})
    url = "/v1/jobs/" + started.json()["id"]
    while time.monotonic() < deadline and api.get(url).json()["status"] != "completed":
        time.sleep(0.05)
    assert api.get(url).json()["result"][0]["page_content"] == "مرحبًا"
    assert api.delete(url).status_code == 200
    assert api.get(url).status_code == 404


@pytest.mark.parametrize(
    ("name", "text", "expected"),
    [
        ("doc.md", "# عنوان\n\nنص", "# عنوان"),
        ("doc.html", "<h1>عنوان</h1><script>hidden</script><p>نص</p>", "# عنوان"),
        ("doc.csv", "الاسم,المبلغ\nعلي,250", "| علي | 250 |"),
        ("doc.txt", "نَصّ عربي ABC 123", "نَصّ عربي ABC 123"),
    ],
)
def test_text(api, name, text, expected):
    result = put(api, name, text.encode())
    assert result.status_code == 200
    assert expected in result.json()[0]["page_content"]
    assert "hidden" not in result.json()[0]["page_content"]


def test_office_and_epub(api):
    for ext, members in [
        ("docx", {"word/document.xml": "<document><body><p><t>اختبار</t></p></body></document>"}),
        (
            "epub",
            {
                "META-INF/container.xml": (
                    '<container><rootfiles><rootfile full-path="book.opf"/></rootfiles></container>'
                ),
                "book.opf": '<package><manifest><item id="c" href="chapter.html"/></manifest>'
                '<spine><itemref idref="c"/></spine></package>',
                "chapter.html": "<html><body><p>اختبار</p></body></html>",
            },
        ),
        (
            "pptx",
            {
                "ppt/presentation.xml": '<presentation xmlns:r="rel"><sldId r:id="r1"/></presentation>',
                "ppt/_rels/presentation.xml.rels": '<Relationships><Relationship Id="r1" '
                'Target="slides/slide1.xml"/></Relationships>',
                "ppt/slides/slide1.xml": "<slide><sp><p><t>اختبار</t></p></sp></slide>",
            },
        ),
    ]:
        archive = io.BytesIO()
        with ZipFile(archive, "w") as zipped:
            for member, content in members.items():
                zipped.writestr(member, content)
        result = put(api, "book." + ext, archive.getvalue())
        assert result.status_code == 200, result.text
        assert "اختبار" in str(result.json())
    data = io.BytesIO()
    with ZipFile(data, "w") as archive:
        archive.writestr(
            "xl/workbook.xml", '<workbook xmlns:r="rel"><sheets><sheet name="المالية" r:id="r1"/></sheets></workbook>'
        )
        archive.writestr(
            "xl/_rels/workbook.xml.rels",
            '<Relationships><Relationship Id="r1" Target="worksheets/sheet1.xml"/></Relationships>',
        )
        archive.writestr(
            "xl/worksheets/sheet1.xml", '<sheet><row><c r="A1"><v>2025</v></c><c r="C1"><v>4000</v></c></row></sheet>'
        )
    result = put(api, "financial.xlsx", data.getvalue())
    assert "| 2025 |  | 4000 |" in result.json()[0]["page_content"]


def test_image_formats_and_model_reuse(api, sample_image):
    with Image.open(sample_image) as image:
        for ext, fmt in [("jpeg", "JPEG"), ("webp", "WEBP"), ("tiff", "TIFF")]:
            data = io.BytesIO()
            extras = {"save_all": True, "append_images": [image]} if fmt == "TIFF" else {}
            image.convert("RGB").save(data, format=fmt, **extras)
            result = put(api, "sample." + ext, data.getvalue())
            assert result.status_code == 200, result.text
            assert len(result.json()) == (2 if fmt == "TIFF" else 1)
    assert api.get("/v1/stats").json()["model_loads"] == 1
    assert api.post("/v1/extract?model=../unknown.onnx", content=b"abc").status_code == 400


def test_local_model_selection(api, sample_image):
    path = sample_image
    for model in ("v1-int8", "models/trained/v1-r004/v1-r004.onnx"):
        result = api.post(
            "/v1/extract", params={"model": model}, files={"file": (path.name, path.read_bytes(), "image/png")}
        )
        assert result.status_code == 200, result.text
        assert result.json()[0]["metadata"]["model"] == model


def test_opt_in_book_is_reopenable(api, tmp_path, monkeypatch, sample_image):
    studio = tmp_path / "studio"
    for module in (config, book_manager, ocr_engine):
        monkeypatch.setattr(module, "OUTPUT_DIR", studio)
    monkeypatch.setattr(config, "HISTORY_DIR", studio / "history")
    monkeypatch.setattr(config, "TRAINING_DIR", studio / "history/training")
    configuration.save_options(Options(save_books=True))
    with pymupdf.open() as doc:
        doc.new_page().insert_text((50, 80), "Document 123")
        result = put(api, "probe.pdf", doc.tobytes(), "application/pdf")
    assert result.status_code == 200, result.text
    book = ocr_engine.open_book(result.json()[0]["metadata"]["book_id"])
    assert book.source.exists() and book.pages[0].text == "Document 123"
    assert (book.output / "book.docx").is_file()
    image_result = put(api, "image.png", sample_image.read_bytes(), "image/png")
    assert image_result.status_code == 200, image_result.text
    image_book = ocr_engine.open_book(image_result.json()[0]["metadata"]["book_id"])
    assert "المبيعات" in image_book.pages[0].text
    assert (image_book.output / "searchable.pdf").is_file()


def test_comparison_with_saved_mistral(tmp_path):
    from web.api.evaluate import compare, saved_mistral
    from web.core.book_manager import write_json

    refs = {"sample.pdf#0": {"category": "تشكيل", "lines": ["نَصّ واضح", "السطر الثاني"]}}
    write_json(tmp_path / "sample.pdf.json", {"pages": [{"index": 0, "markdown": "نَصّ واضح\nالسطر الثاني"}]})
    result = compare(refs, saved_mistral(tmp_path, refs))
    assert result["overall"]["cer_pct"] == 0
    assert result["overall"]["mark_f1_pct"] == 100
    assert result["overall"]["order_pct"] == 100
    with pytest.raises(ValueError):
        compare(refs, {})


def test_live_page_progress_and_cancel(api, monkeypatch):
    import threading

    reached = threading.Event()
    release = threading.Event()
    original = jobs.extract

    def slow(*args, progress, **kwargs):
        def report(stage, count, total, model=""):
            progress(stage, count, total, model)
            if count == 1 and stage == "reading":
                reached.set()
                release.wait(5)

        return original(*args, progress=report, **kwargs)

    monkeypatch.setattr(jobs, "extract", slow)
    with pymupdf.open() as doc:
        for i in range(3):
            doc.new_page().insert_text((60, 80), f"Page number {i}")
        payload = doc.tobytes()
    url = "/v1/jobs"
    try:
        first = api.post(url, files={"file": ("one.pdf", payload, "application/pdf")}).json()["id"]
        assert reached.wait(5)
        second = api.post(url, files={"file": ("two.pdf", payload, "application/pdf")}).json()["id"]
        live = api.get(url).json()
        assert [(row["status"], row["pages"], row["total"]) for row in live] == [("running", 1, 3), ("queued", 0, None)]
        assert all("result" not in row for row in live)
        assert api.get(f"{url}/{first}").json()["stage"] == "reading"
        assert api.delete(f"{url}/{second}").status_code == 200
        assert api.delete(f"{url}/{first}").status_code == 200
    finally:
        release.set()
    deadline = time.monotonic() + 5
    while api.get(url).json() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not api.get(url).json()
    assert api.get(f"{url}/{first}").json()["status"] == "cancelled"
    assert api.get(f"{url}/{second}").json()["status"] == "cancelled"


def test_native_table_assets_and_saved_request_link(api, tmp_path, monkeypatch):
    studio = tmp_path / "studio"
    for module in (config, book_manager, ocr_engine):
        monkeypatch.setattr(module, "OUTPUT_DIR", studio)
    monkeypatch.setattr(config, "HISTORY_DIR", studio / "history")
    monkeypatch.setattr(config, "TRAINING_DIR", studio / "history/training")
    configuration.save_options(Options(save_books=True))
    with pymupdf.open() as doc:
        page = doc.new_page()
        for x in (50, 150, 250):
            page.draw_line((x, 60), (x, 120))
        for y in (60, 90, 120):
            page.draw_line((50, y), (250, y))
        for i, item in enumerate(("Item", "Cost", "Transport", "1500")):
            page.insert_text((60 + i % 2 * 100, 80 + i // 2 * 30), item)
        result = put(api, "table.pdf", doc.tobytes(), "application/pdf")
    assert result.status_code == 200, result.text
    row = result.json()[0]
    assert "| Transport | 1500 |" in row["page_content"]
    key = row["metadata"]["book_id"]
    book = ocr_engine.open_book(key)
    asset = book.pages[0].assets[0]
    assert (book.original / "assets" / asset.file).is_file()
    assert api.get("/v1/stats").json()["recent"][0]["book_id"] == key
    assert not api.get("/v1/jobs").json()


def test_legacy_api_history_survives_upgrade(tmp_path, monkeypatch):
    import sqlite3

    monkeypatch.setattr(jobs, "PRIVATE", tmp_path)
    monkeypatch.setattr(configuration, "RESOURCE_LOCK", tmp_path / "compute.lock")
    db = sqlite3.connect(tmp_path / "stats.sqlite3")
    db.execute(
        "CREATE TABLE requests (id TEXT PRIMARY KEY,stamp INTEGER,state TEXT,pages INTEGER,"
        "seconds REAL,model TEXT,code INTEGER,error TEXT)"
    )
    db.execute(
        "INSERT INTO requests VALUES (?,?,?,?,?,?,?,?)", ("old", time.time(), "completed", 302, 292.0, "v1", 200, "")
    )
    db.commit()
    db.close()
    queue = jobs.Queue()
    try:
        info = queue.stats()
        assert info["pages"] == 302 and info["recent"][0]["book_id"] is None
    finally:
        queue.close()


def test_pdf_logical_arabic_and_mixed_numbers(api):
    lines = ["اللغة العربية جميلة", "اللغة العربية جميلة ABC 123", "القراءةُ توسّع آفاق المعرفة 123."]
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_font(fontname="cairo", fontfile=str(config.FONTS_DIR / "Cairo.ttf"))
        for i, line in enumerate(lines):
            page.insert_text((60, 70 + 40 * i), line, fontname="cairo", fontsize=20)
        data = doc.tobytes()
    result = put(api, "arabic.pdf", data, "application/pdf")
    assert result.status_code == 200
    section = result.json()[0]
    assert section["metadata"]["extraction_method"] == "native"
    assert section["page_content"].splitlines()[::2] == lines
    assert api.get("/v1/stats").json()["model_loads"] == 0


def test_table_empty_column_with_real_width_is_retained():
    from types import SimpleNamespace

    from web.api.extraction import table_rows

    cells = [(0, 0, 50, 20), (50, 0, 100, 20), (100, 0, 150, 20)]
    grid = SimpleNamespace(rows=[SimpleNamespace(cells=cells)], extract=lambda: [["الاسم", "", "القيمة"]])
    assert table_rows(grid) == [["الاسم", "", "القيمة"]]
