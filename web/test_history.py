"""Offline checks with a private database and disposable book revisions."""

import json
from zipfile import ZipFile

import pytest
from PIL import Image, ImageDraw

from web import config
from web.core.book_manager import BookSession, write_json
from web.core.corrections import record_book, sync_history, training_zip
from web.core.history import database, initialize, operation_log
from web.core.runner import ProcessManager


@pytest.fixture()
def archive(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "MODELS_DIR", tmp_path / "models")
    monkeypatch.setattr(config, "MODEL_DIR", tmp_path / "models/waraqa")
    monkeypatch.setattr(config, "TRAINED_MODELS_DIR", tmp_path / "models/trained")
    monkeypatch.setattr(config, "RUNS_DIR", tmp_path / "runs")
    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(config, "HISTORY_DIR", tmp_path / "history")
    monkeypatch.setattr(config, "TRAINING_DIR", tmp_path / "history/training")
    initialize()
    return tmp_path


def test_process_logs_success_failure_stop_and_recovery(archive):
    with ProcessManager("اختبار") as job:
        list(job.run([config.PYTHON, "-c", "print('نجاح')"]))
    assert "نجاح" in operation_log(job.record.id)
    with pytest.raises(RuntimeError), ProcessManager("خطأ") as job:
        list(job.run([config.PYTHON, "-c", "raise SystemExit(2)"]))
    with ProcessManager("إلغاء") as job:
        job.stop()
    with database() as db:
        db.execute("INSERT INTO operations(kind,started,status) VALUES('test','2026','جارية')")
    initialize(recover=True)
    with database() as db:
        rows = db.execute("SELECT status FROM operations ORDER BY id").fetchall()
    assert [r[0] for r in rows] == ["اكتملت", "فشلت", "أُوقفت", "انقطعت"]


def test_release_names_and_unfinished_exports(archive):
    from web.core.releases import next_release

    first = next_release("v1.safetensors")
    assert first == archive / "models/trained/v1-r001/v1-r001.onnx"
    first.parent.mkdir(parents=True)
    (first.parent / ".building").touch()
    first.touch()
    assert str(first) not in config.scan_custom_models()
    assert next_release(first.with_suffix(".safetensors")).stem == "v1-r002"
    assert next_release("v1-fp32.onnx", "", "int8") == archive / "models/trained/v1-int8-r001/v1-int8-r001.onnx"
    assert next_release("scratch", "قارئ عربي.onnx").stem == "قارئ عربي-r001"
    for invalid in ("../bad", r"C:\bad", "a:b", ".onnx", "model."):
        with pytest.raises(ValueError):
            next_release("scratch", invalid)


def test_release_provenance_survives_database_rebuild(archive, monkeypatch):
    from web.core import releases

    monkeypatch.setattr(releases, "inspect_model", lambda p: ("INT8" if "int8" in p.stem else "FP32", None))
    original = config.MODEL_DIR / "pytorch/v1.safetensors"
    original.parent.mkdir(parents=True)
    original.write_bytes(b"initial")

    def publish(source, mode=None):
        dst = releases.next_release(source, "", mode)
        with ProcessManager("اختبار") as job:
            record = releases.begin_release(job, ["--src" if mode else "--base", str(source), "--out", str(dst)], mode)
            dst.write_bytes(b"onnx")
            if not mode:
                dst.with_suffix(".safetensors").write_bytes(b"checkpoint")
                write_json(dst.parent / "training.json", {"real_used": 4, "real_presentations": 8})
            releases.publish_release(job, record)
        assert str(dst) in config.scan_custom_models()
        return dst

    first = publish(original)
    second = publish(first.with_suffix(".safetensors"))
    compressed = publish(second, "int8")
    assert original.read_bytes() == b"initial"
    assert not config.RUNS_DIR.exists()
    assert config.scan_model_files(".safetensors")[0] == original
    with database() as db:
        db.execute("DELETE FROM model_releases")
    (first.parent.parent / "other").mkdir()
    (first.parent.parent / "other/release.json").write_text("{", encoding="utf8")
    releases.sync_releases()
    releases.sync_releases()
    records = {r["name"]: r for r in releases.release_history()}
    assert len(records) == 3
    child = records[compressed.stem]
    assert child["lineage"] == [first.stem, second.stem]
    assert child["origin"]["bytes"] == len(b"initial")
    assert child["source"]["path"] == str(second)
    assert child["training"] == records[second.stem]["training"]
    assert child["training"]["real_used"] == 4


def _book(directory):
    from waraqa.book.page import Line, Page

    directory.mkdir()
    src = directory / "image.png"
    image = Image.new("L", (300, 40), "white")
    canvas = ImageDraw.Draw(image)
    for x in range(10, 290, 8):
        canvas.rectangle((x, 8, x + 4, 30), fill=0)
    image.save(src)
    page = Page("p1", 300, 40, [Line((2, 2, 298, 38), "قبل", "abc")], [0], [], [], image_path=str(src))
    book = BookSession(directory, "كتاب", False, "", [page], src)
    _commit(book, "exports", "قبل")
    return book


def _commit(book, revision, value):
    dest = book.directory / revision
    (dest / "pages").mkdir(parents=True)
    (dest / "book.jsonl").write_text("{}\n", encoding="utf8")
    book.pages[0].lines[0].text = value
    write_json(dest / "pages/p1.json", book.pages[0].to_dict())
    if revision != "exports":
        write_json(dest / "parent.json", {"revision": book.revision})
    with ProcessManager("حفظ", book.title) as job:
        book.publish(revision)
        record_book(book, job)
        assert not job.record.warning


def test_newest_label_and_undo_without_losing_history(archive):
    book = _book(archive / "ocr-a")
    _commit(book, "revision-1", "أول")
    _commit(book, "revision-2", "ثان")
    _commit(book, "revision-3", "ثان")
    assert sync_history() == 1
    with ZipFile(training_zip()) as z:
        name, label = z.read("labels.tsv").decode().strip().split("\t")
        assert label == "ثان" and z.read(name).startswith(b"\x89PNG")
        assert json.loads(z.read("manifest.jsonl"))["original"] == "قبل"
    _commit(book, "revision-4", "قبل")
    assert sync_history() == 0
    assert (config.TRAINING_DIR / "labels.tsv").read_bytes() == b""
    with database() as db:
        assert [tuple(row) for row in db.execute("SELECT old,new FROM edits ORDER BY id")] == [
            ("قبل", "أول"),
            ("أول", "ثان"),
            ("ثان", "قبل"),
        ]


def test_identical_crops_exclusions_and_reimport(archive):
    a = _book(archive / "ocr-a")
    b = _book(archive / "ocr-b")
    _commit(a, "revision-1", "جديد")
    _commit(b, "revision-2", "جديد")
    assert sync_history() == 1
    _commit(a, "revision-3", "😀")
    _commit(b, "revision-4", "")
    with database() as db:
        db.execute("DELETE FROM edits")
        db.execute("DELETE FROM versions")
        db.execute("DELETE FROM operations")
    assert sync_history() == sync_history() == 0
    with database() as db:
        assert db.execute("SELECT count(*) FROM edits").fetchone()[0] == 4
        assert db.execute("SELECT count(*) FROM edits WHERE reason!=''").fetchone()[0] == 2
