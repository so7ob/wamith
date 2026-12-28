"""Durable OCR requests independent of a browser's Gradio generator."""

import inspect
import json
import logging
import shutil
import sqlite3
import threading
import time
from pathlib import Path

from web import config

from .history import database, operation_log, timestamp
from .ocr_engine import convert_ocr, open_book
from .runner import ProcessManager

_guard = threading.Lock()
_wake = threading.Event()
_worker = None


def submit_ocr(*args):
    bound = inspect.signature(convert_ocr).bind(*args)
    bound.apply_defaults()
    values = dict(bound.arguments)
    values.pop("operation_id", None)
    upload = config.existing_path(values["upload"])
    queued = config.new_run("queued")
    local = queued / upload.name
    shutil.copy2(upload, local)
    values["upload"] = str(local)
    packed = list(values.values())
    title = values["title"] or upload.stem
    with database() as db:
        op = db.execute(
            "INSERT INTO operations(kind,started,status,detail,output) VALUES(?,?,?,?,?)",
            ("قراءة ملف", timestamp(), "في الانتظار", title, str(queued)),
        ).lastrowid
        db.execute(
            "INSERT INTO job_progress(operation,model,arguments,changed) VALUES(?,?,?,?)",
            (op, values["custom"] or values["version"], json.dumps(packed, ensure_ascii=False), timestamp()),
        )
    _ensure_worker()
    return op


def _ensure_worker():
    global _worker
    with _guard:
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_run, name="waraqa-ocr-queue", daemon=True)
            _worker.start()
        _wake.set()


def _run():
    while True:
        try:
            _process_next()
        except sqlite3.OperationalError:
            logging.getLogger("waraqa.reader").exception("OCR queue database unavailable")
            _wake.wait(1)
            _wake.clear()


def _process_next():
    with database() as db:
        row = db.execute("""SELECT o.id,j.arguments FROM operations o JOIN job_progress j ON j.operation=o.id
            WHERE o.status='في الانتظار' ORDER BY o.id LIMIT 1""").fetchone()
    if row is None:
        _wake.wait(1)
        _wake.clear()
        return
    if ProcessManager._active is not None:
        _wake.wait(0.25)
        _wake.clear()
        return
    last = ""
    try:
        for message, _ in convert_ocr(*json.loads(row["arguments"]), operation_id=row["id"]):
            last = message
    except Exception as exc:
        logging.getLogger("waraqa.reader").exception("queued OCR failed: %s", row["id"])
        last = str(exc)
    with database() as db:
        current = db.execute("SELECT status FROM operations WHERE id=?", (row["id"],)).fetchone()
        # If another job briefly acquired the slot, retain the queued request.
        if current and current["status"] == "في الانتظار" and "هناك عملية جارية" not in last:
            db.execute(
                "UPDATE operations SET status='فشلت',error=?,finished=? WHERE id=?",
                (last, timestamp(), row["id"]),
            )
    time.sleep(0.15)


def watch_ocr(operation):
    previous = None
    while True:
        with database() as db:
            row = db.execute("SELECT status,output,error FROM operations WHERE id=?", (operation,)).fetchone()
        if not row:
            raise ValueError("لم يتم العثور على المهمة.")
        status = row["status"]
        log = f"المهمة #{operation} · {status}\n" + operation_log(operation)
        if status in ("في الانتظار", "جارية"):
            if log != previous:
                yield log, None
                previous = log
            time.sleep(0.35)
            continue
        if status in ("اكتملت", "تنبيه"):
            directory = Path(row["output"])
            if not (directory / "studio.json").is_file():
                directory = directory.parent
            try:
                book = open_book(directory.name)
            except Exception:
                logging.getLogger("waraqa.reader").exception("cannot open completed OCR job: %s", operation)
                yield log + "\n⚠ اكتملت المعالجة وتعذر فتح المعاينة. افتح الكتاب من المكتبة أو راجع سجل الأخطاء.", None
            else:
                yield log, book
        else:
            yield log + "\n⚠ " + (row["error"] or status), None
        return


def cancel_job(operation):
    if operation is None:
        return "اختر مهمة."
    with database() as db:
        count = db.execute(
            "UPDATE operations SET status='أُوقفت',finished=? WHERE id=? AND status='في الانتظار'",
            (timestamp(), int(operation)),
        ).rowcount
    if count:
        return "أُلغيت المهمة المنتظرة."
    return ProcessManager.stop(operation=int(operation))
