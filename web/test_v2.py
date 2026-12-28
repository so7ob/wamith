"""V2 regression tests. All mutable data uses pytest temporary folders."""

import json
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest
from PIL import Image
from pypdfium2 import PdfiumError

from waraqa.book.page import Line, Page
from web import config
from web.core import book_manager, ocr_engine
from web.core.book_manager import BookSession, LazyPages, write_json
from web.core.drafts import save_payload
from web.core.history import database, initialize
from web.core.importer import inspect_upload, page_selection
from web.core.library import entries, filtered, modify
from web.core.selection_export import write_geometry


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    root = tmp_path / "studio"
    root.mkdir()
    for module in (config, book_manager, ocr_engine):
        monkeypatch.setattr(module, "OUTPUT_DIR", root)
    monkeypatch.setattr(config, "HISTORY_DIR", root / "history")
    monkeypatch.setattr(config, "TRAINING_DIR", root / "history/training")
    initialize()
    return root


def make_book(root, key, count=3):
    directory = root / key
    folder = directory / "exports/pages"
    folder.mkdir(parents=True)
    image = directory / "source.png"
    Image.new("RGB", (200, 80), "white").save(image)
    pages = []
    for i in range(count):
        page = Page(
            f"p{i:04d}", 200, 80, [Line((3, 5, 180, 28), "العَرَبِيَّة 123 ABC", "abc")], [0], [], [], image_path=str(image)
        )
        write_json(folder / f"{page.name}.json", page.to_dict())
        pages.append(page)
    (folder.parent / "book.html").write_text("<html>test</html>", encoding="utf8")
    book = BookSession(directory, "images", True, "", pages, image)
    book.publish()
    return book


def test_lazy_open_and_missing_source(workspace):
    book = make_book(workspace, "ocr-abc", 20)
    opened = ocr_engine.open_book(book.directory.name)
    assert isinstance(opened.pages, LazyPages)
    assert len(opened.pages.cache) == 1
    for i in range(20):
        opened.pages[i]
    assert len(opened.pages.cache) <= 12
    opened.source.unlink()
    opened = ocr_engine.open_book(book.directory.name)
    assert opened.pages[0].lines
    (book.output / "pages/p0000.json").write_text("{", encoding="utf8")
    with pytest.raises(ValueError):
        ocr_engine.open_book(book.directory.name)


def test_draft_restores_without_training_publication(workspace):
    book = make_book(workspace, "ocr-draft")
    data = {"session": book.directory.name, "revision": "exports", "page": "p0000", "edits": {"line-0": "نصٌ مصحَّح"}}
    save_payload(json.dumps(data, ensure_ascii=False))
    restored = ocr_engine.open_book(book.directory.name)
    assert restored.pages[0].lines[0].text == "نصٌ مصحَّح"
    assert restored.dirty
    assert ocr_engine.open_book(book.directory.name, restore_drafts=False).pages[0].lines[0].text != "نصٌ مصحَّح"
    with database() as db:
        assert db.execute("SELECT count(*) FROM samples").fetchone()[0] == 0


def test_duplicate_title_archive_and_restore(workspace):
    a = make_book(workspace, "ocr-a")
    b = make_book(workspace, "ocr-b")
    assert {r["id"] for r in entries()} == {a.directory.name, b.directory.name}
    modify(a.directory.name, status="deleted", favorite=True)
    assert [r["id"] for r in filtered()] == [b.directory.name]
    assert [r["id"] for r in filtered(status="deleted")] == [a.directory.name]
    modify(a.directory.name, status="active")
    assert len(filtered()) == 2 and a.source.is_file()


def test_range_validation_and_geometry(workspace):
    assert page_selection("1-3,5,5", 5, "odd") == [1, 3, 5]
    for spec in ["0", "3-1", "1-999999999", "1,,2", "wrong"]:
        with pytest.raises(ValueError):
            page_selection(spec, 5)
    book = make_book(workspace, "ocr-geo")
    write_geometry(book, book.output)
    root = ET.parse(book.output / "book.alto.xml").getroot()
    assert len(root.findall(".//{*}Page")) == 3
    assert "العَرَبِيَّة 123 ABC" in (book.output / "book.hocr").read_text(encoding="utf8")
    assert json.loads((book.output / "book.json").read_text(encoding="utf8"))[0]["lines"][0]["text"].endswith("123 ABC")
    pic, total, _ = inspect_upload(book.source)
    assert total == 1 and pic.width == 200
    broken = workspace / "broken.pdf"
    broken.write_bytes(b"broken")
    with pytest.raises(PdfiumError):
        inspect_upload(broken)


def test_new_correction_needs_approval(workspace):
    from web.core.corrections import review_samples
    from web.core.history import timestamp

    config.TRAINING_DIR.mkdir(parents=True)
    (config.TRAINING_DIR / "images").mkdir()
    Image.new("L", (20, 20), "white").save(config.TRAINING_DIR / "images/line.png")
    with database() as db:
        op = db.execute(
            "INSERT INTO operations(kind,started,status) VALUES('test',?,'اكتملت')", (timestamp(),)
        ).lastrowid
        db.execute("INSERT INTO versions VALUES('ocr-book','revision-r','test',?,?)", (timestamp(), op))
        edit = db.execute(
            """INSERT INTO edits(operation,page,number,item,box,old,new,original,image,label,reason)
            VALUES(?,'p1',1,'line-0','[0,0,20,20]','قبل','بعد','قبل','images/line.png','بعد','')""",
            (op,),
        ).lastrowid
        db.execute("INSERT INTO correction_reviews(edit,approved,changed) VALUES(?,0,?)", (edit, timestamp()))
        assert db.execute("SELECT count(*) FROM samples").fetchone()[0] == 0
    assert review_samples([edit], True, "خطأ حرف") == 1
    assert review_samples([edit], False) == 0


def test_backup_restore_to_separate_home(workspace, monkeypatch):
    import sqlite3

    from web.core.settings import backup, restore_backup

    home = workspace.parent
    monkeypatch.setattr(config, "STUDIO_HOME", home)
    monkeypatch.setattr(config, "MODELS_DIR", home / "models")
    monkeypatch.setattr(config, "DATA_DIR", home / "data")
    book = make_book(workspace, "ocr-backup")
    model = home / "models/waraqa/v1.onnx"
    model.parent.mkdir(parents=True)
    model.write_bytes(b"test model bytes")
    with database() as db:
        op = db.execute(
            "INSERT INTO operations(kind,started,status,output) VALUES(?,?,?,?)",
            ("test", "2026-01-01", "اكتملت", str(book.directory)),
        ).lastrowid
        db.execute(
            "INSERT INTO job_progress(operation,model,arguments,changed) VALUES(?,?,?,?)",
            (op, str(model), json.dumps([str(book.source), str(model)]), "2026-01-01"),
        )
        manifest = {"files": [{"path": str(model), "sha256": "hash"}]}
        db.execute(
            "INSERT INTO model_releases(name,family,serial,saved,manifest) VALUES(?,?,?,?,?)",
            ("v1-r001", "v1", 1, "2026-01-01", json.dumps(manifest)),
        )
    backup()
    snapshot = next(home.glob("backup-*"))
    restore_backup(snapshot)
    restored = next(home.glob("restored-*"))
    assert (restored / "studio/ocr-backup/source.png").read_bytes() == book.source.read_bytes()
    with sqlite3.connect(restored / "studio/history/private/studio.sqlite3") as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert (
            Path(db.execute("SELECT output FROM operations WHERE id=?", (op,)).fetchone()[0])
            == restored / "studio/ocr-backup"
        )
        saved_model, arguments = db.execute(
            "SELECT model,arguments FROM job_progress WHERE operation=?", (op,)
        ).fetchone()
        assert Path(saved_model) == restored / "models/waraqa/v1.onnx"
        assert Path(json.loads(arguments)[0]) == restored / "studio/ocr-backup/source.png"
        files = json.loads(db.execute("SELECT manifest FROM model_releases").fetchone()[0])["files"]
        assert Path(files[0]["path"]) == Path(saved_model)
        assert files[0]["archived_path"] == str(model)


def test_cancel_running_child():
    import threading
    import time

    from web.core.runner import ProcessManager

    errors = []
    with ProcessManager() as job:

        def run():
            try:
                list(job.run([config.PYTHON, "-u", "-c", "import time; print('ready',flush=True); time.sleep(60)"]))
            except Exception as exc:
                errors.append(exc)

        thread = threading.Thread(target=run)
        thread.start()
        deadline = time.monotonic() + 8
        while job.process is None and time.monotonic() < deadline:
            time.sleep(0.05)
        assert job.process is not None
        process = job.process
        job.stop()
        thread.join(8)
        assert not thread.is_alive() and process.poll() is not None
        assert errors and isinstance(errors[0], InterruptedError)


def test_native_text_selected_page(tmp_path):
    import pymupdf

    from web.core.native_pdf import extract_native

    path = tmp_path / "native.pdf"
    with pymupdf.open() as doc:
        doc.new_page().insert_text((60, 60), "First 123")
        doc.new_page().insert_text((60, 60), "Second 456")
        doc.save(path)
    output = tmp_path / "result"
    extract_native(path, output, "2")
    p = Page.from_dict(json.loads((output / "pages/p0001.json").read_text(encoding="utf8")))
    assert p.page_number == 2 and p.source.has_text
    assert p.lines[0].text == "Second 456"


def test_draft_conflict_and_page_state(workspace):
    from web.core.drafts import conflict_choices, recover_conflict
    from web.core.library import metadata, page_status, set_page_state

    book = make_book(workspace, "ocr-conflict")
    base = {
        "session": book.directory.name,
        "revision": "exports",
        "page": "p0000",
        "cursor": {"line": "line-0", "offset": 3},
    }
    for editor, text in [("tab-a", "النص الأول"), ("tab-b", "النص الثاني")]:
        save_payload(json.dumps({**base, "editor": editor, "edits": {"line-0": text}}, ensure_ascii=False))
    book = ocr_engine.open_book(book.directory.name)
    assert book.pages[0].lines[0].text == "النص الثاني"
    assert metadata(book.directory.name)["cursors"]["p0000"]["offset"] == 3
    choices = conflict_choices(book)
    assert len(choices) == 1
    recover_conflict(book, choices[0][1])
    assert book.pages[0].lines[0].text == "النص الأول"
    set_page_state(book.directory.name, "p0000", "معتمدة", "exports")
    assert page_status(metadata(book.directory.name), "p0000") == "معتمدة"
    with pytest.raises(ValueError, match="أحدث"):
        set_page_state(book.directory.name, "p0000", "معتمدة", "revision-stale")


def test_confidence_only_matches_original_text(workspace):
    from web.core.visual_renderer import reader_html

    book = make_book(workspace, "ocr-confidence")
    root = book.directory / "original.confidence"
    root.mkdir()
    line = book.pages[0].lines[0]
    write_json(root / "p0000.json", [{"box": list(line.box), "text": line.text, "score": 0.42}])
    assert 'data-confidence="0.420000"' in reader_html(book)
    line.text = "نص مصحح"
    assert 'data-confidence="0.420000"' not in reader_html(book)


def test_queued_request_survives_without_worker(workspace, monkeypatch):
    from web.core import background

    book = make_book(workspace, "ocr-queued")
    monkeypatch.setattr(background, "_ensure_worker", lambda: None)
    op = background.submit_ocr(str(book.source), "", 1, "v1", None, True, "اختبار طابور", "")
    with database() as db:
        row = db.execute(
            "SELECT status,arguments FROM operations JOIN job_progress ON operations.id=operation WHERE id=?", (op,)
        ).fetchone()
        assert row["status"] == "في الانتظار"
        copy = Path(json.loads(row["arguments"])[0])
        assert copy.is_file() and copy != book.source
    assert "أُلغيت" in background.cancel_job(op)
    assert list(background.watch_ocr(op))[-1][1] is None


def test_dataset_split_rejects_copied_image(tmp_path):
    from web.core.datasets import assert_disjoint

    training = tmp_path / "training"
    heldout = tmp_path / "heldout"
    training.mkdir()
    heldout.mkdir()
    (training / "a.png").write_bytes(b"same-image")
    (heldout / "b.png").write_bytes(b"same-image")
    (training / "labels.tsv").write_text("a.png\tنص\n", encoding="utf-8")
    (heldout / "labels.tsv").write_text("b.png\tنص\n", encoding="utf-8")
    with pytest.raises(ValueError, match="مطابقة"):
        assert_disjoint([training], [heldout])
    (heldout / "b.png").write_bytes(b"diff-image")
    assert_disjoint([training], [heldout])


def test_local_document_blocks_remote_scripts():
    from starlette.applications import Starlette
    from starlette.middleware import Middleware
    from starlette.responses import HTMLResponse, JSONResponse
    from starlette.routing import Route
    from starlette.testclient import TestClient

    from web.core.local_http import LocalDocumentPolicy

    async def html_page(request):
        return HTMLResponse("<p>local studio</p>")

    async def status(request):
        return JSONResponse({"ok": True})

    app = Starlette(
        routes=[Route("/", html_page), Route("/status", status)],
        middleware=[Middleware(LocalDocumentPolicy)],
    )
    with TestClient(app) as client:
        policy = client.get("/").headers["content-security-policy"]
        assert "script-src 'self'" in policy and "connect-src 'self'" in policy
        assert "cdnjs.cloudflare.com" not in policy
        assert "content-security-policy" not in client.get("/status").headers



def test_api_task_legacy_matching_and_explicit_link(workspace):
    import sqlite3
    from contextlib import closing
    from datetime import datetime

    from web.core.corrections import index_import
    from web.core.history import private_dir
    from web.core.task_records import task_records
    from web.ui.jobs import inspect_task

    book = make_book(workspace, "ocr-api", 2)
    modify(book.directory.name, model="v1")
    (book.output / "book.txt").write_text("اختبار <b>النص</b>", encoding="utf8")
    (book.output / "book.jsonl").write_text("{}\n{}\n", encoding="utf8")
    index_import(book.directory)
    row = task_records()[0]
    assert row["status"] == "مستوردة"
    stamp = int(datetime.fromisoformat(row["saved"]).timestamp())
    path = private_dir() / "api" / "stats.sqlite3"
    path.parent.mkdir()
    with closing(sqlite3.connect(path)) as db:
        db.execute("CREATE TABLE requests(id,stamp,state,pages,seconds,model,code,error)")
        db.execute("INSERT INTO requests VALUES('a',?,'completed',2,12.5,'v1',200,'')", (stamp,))
        db.commit()
        row = task_records()[0]
        assert row["inferred"] and row["status"] == "اكتملت"
        html, details = inspect_task(row["id"])
        assert "&lt;b&gt;النص&lt;/b&gt;" in html and "12.50" in details and "HTTP 200" in details
        db.execute("INSERT INTO requests VALUES('b',?,'completed',2,18,'v1',200,'')", (stamp,))
        db.commit()
        assert task_records()[0]["request"] is None
        db.execute("CREATE TABLE request_books(id,book_id)")
        db.execute("INSERT INTO request_books VALUES('b','ocr-api')")
        db.commit()
        row = task_records()[0]
        assert not row["inferred"] and row["request"]["id"] == "b"
        (book.output / "pages/p0000.json").unlink()
        assert task_records()[0]["status"] == "نتيجة ناقصة"
        assert "data-open-book" not in inspect_task(row["id"])[0]
    with database() as db:
        assert db.execute("SELECT status FROM operations").fetchone()[0] == "مستوردة"
