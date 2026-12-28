"""Bounded extraction queue with page-level progress and a private technical log."""

import logging
import sqlite3
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from uuid import uuid4

import psutil
from filelock import Timeout

from .configuration import PRIVATE, Options, resource_lock
from .documents import InvalidDocument
from .extraction import Cancelled, Reader, extract

MAX_QUEUE = 8
MAX_RESULTS = 24
TTL = 900
MAX_SECONDS = 1800
_LOG = logging.getLogger("waraqa.api")
_pdf = threading.Lock()


@dataclass
class Job:
    path: Path
    name: str
    mime: str
    options: Options
    retain: bool
    id: str = field(default_factory=lambda: uuid4().hex)
    started: float = field(default_factory=time.monotonic)
    done: threading.Event = field(default_factory=threading.Event)
    cancelled: threading.Event = field(default_factory=threading.Event)
    state: str = "queued"
    stage: str = "queued"
    error: str = ""
    code: int = 200
    pages: int = 0
    total: int | None = None
    result: list | None = None
    finished: float = 0
    processing_started: float = 0
    model: str = ""
    book_id: str = ""
    future: Future | None = None

    def checkpoint(self):
        if self.cancelled.is_set():
            raise Cancelled()
        if time.monotonic() - self.started > MAX_SECONDS:
            raise InvalidDocument("انتهت مهلة المعالجة. جرّب ملفاً أصغر.", 504)

    def progress(self, stage, completed, total, model=""):
        self.checkpoint()
        self.stage = stage
        if total is not None:
            self.total = total
        self.pages = completed
        if model:
            self.model = model

    def info(self, *, result=True):
        now = self.finished or time.monotonic()
        duration = max(0, now - self.processing_started) if self.processing_started else 0
        rate = self.pages / duration if duration else 0
        eta = None
        if self.stage == "reading" and rate and self.total and self.pages < self.total:
            eta = round((self.total - self.pages) / rate)
        data = {
            "id": self.id,
            "status": self.state,
            "stage": self.stage,
            "pages": self.pages,
            "total": self.total,
            "elapsed_seconds": round(now - self.started, 1),
            "pages_per_minute": round(60 * rate, 1) if rate else None,
            "eta_seconds": eta,
            "model": self.model,
            "error": self.error,
            "book_id": self.book_id or None,
        }
        if result:
            data["result"] = self.result if self.state == "completed" else None
        return data


class Queue:
    def __init__(self):
        self.lock = threading.RLock()
        self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="waraqa-api")
        self.jobs = {}
        self.readers = []
        self.busy_readers = []
        self.active = 0
        self.resource = resource_lock()
        self.stopping = False
        self.db = PRIVATE / "stats.sqlite3"
        PRIVATE.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS requests (
                id TEXT PRIMARY KEY, stamp INTEGER, state TEXT, pages INTEGER, seconds REAL,
                model TEXT, code INTEGER, error TEXT)""")
            db.execute("CREATE TABLE IF NOT EXISTS request_books (id TEXT PRIMARY KEY, book_id TEXT NOT NULL)")
            db.execute("DELETE FROM requests WHERE stamp < ?", (time.time() - 90 * 86400,))
            db.execute("DELETE FROM request_books WHERE id NOT IN (SELECT id FROM requests)")
            db.commit()

    def submit(self, job):
        with self.lock:
            self.prune()
            if self.stopping or sum(not j.done.is_set() for j in self.jobs.values()) >= MAX_QUEUE:
                raise InvalidDocument("طابور المعالجة ممتلئ. أعد المحاولة لاحقاً.", 429)
            self.jobs[job.id] = job
            job.future = self.pool.submit(self.run, job)

    def prune(self):
        completed = [j for j in self.jobs.values() if j.done.is_set()]
        for i, job in enumerate(completed):
            if time.monotonic() - job.finished > TTL or i < len(completed) - MAX_RESULTS:
                self.jobs.pop(job.id, None)

    @contextmanager
    def slot(self, job):
        # MuPDF and book publication share process-wide state. Waiting jobs stay visibly queued.
        exclusive = job.path.suffix == ".pdf" or job.options.save_books
        guard = _pdf if exclusive else None
        while True:
            job.checkpoint()
            with self.lock:
                if self.active < job.options.concurrency and (guard is None or guard.acquire(False)):
                    try:
                        if not self.active:
                            self.resource.acquire()
                    except Timeout:
                        if guard is not None:
                            guard.release()
                    else:
                        self.active += 1
                        reader = self.readers.pop() if self.readers else Reader()
                        self.busy_readers.append(reader)
                        job.state = "running"
                        job.processing_started = time.monotonic()
                        break
            job.cancelled.wait(0.1)
        try:
            yield reader
        finally:
            with self.lock:
                self.active -= 1
                self.busy_readers.remove(reader)
                self.readers.append(reader)
                if guard is not None:
                    guard.release()
                if not self.active:
                    self.resource.release()

    def run(self, job):
        try:
            with self.slot(job) as reader:
                job.checkpoint()
                job.result, job.pages = extract(
                    job.path, job.name, job.mime, job.options, reader, job.checkpoint, progress=job.progress
                )
                job.book_id = job.result[0]["metadata"].get("book_id", "")
                job.state = "completed"
        except Cancelled:
            job.state, job.code, job.error = "cancelled", 409, "أُلغيت المعالجة."
        except InvalidDocument as exc:
            job.state, job.code, job.error = "failed", exc.status, str(exc)
        except Exception as exc:
            job.state = "failed"
            job.code = 503 if isinstance(exc, FileNotFoundError) else 422
            job.error = (
                "تحقق من توفر النماذج المحلية." if job.code == 503 else "تعذرت قراءة الملف. تحقق من سلامته وصيغته."
            )
            _LOG.error("request=%s exception=%s", job.id, type(exc).__name__)
        finally:
            self.finish(job)

    def finish(self, job):
        job.finished = time.monotonic()
        job.stage = job.state
        try:
            job.path.unlink(missing_ok=True)
            with closing(sqlite3.connect(self.db)) as db:
                db.execute(
                    "INSERT INTO requests VALUES (?,?,?,?,?,?,?,?)",
                    (
                        job.id,
                        int(time.time()),
                        job.state,
                        job.pages,
                        job.finished - job.started,
                        job.model,
                        job.code,
                        job.error,
                    ),
                )
                if job.book_id:
                    db.execute("INSERT INTO request_books VALUES (?,?)", (job.id, job.book_id))
                db.commit()
        except (OSError, sqlite3.Error) as exc:
            _LOG.error("request=%s cleanup=%s", job.id, type(exc).__name__)
        finally:
            with self.lock:
                job.done.set()
                if not job.retain:
                    self.jobs.pop(job.id, None)
                self.prune()

    def get(self, key):
        with self.lock:
            self.prune()
            job = self.jobs.get(key)
            if job and job.retain:
                return job
        raise InvalidDocument("المهمة غير موجودة أو انتهت مدة الاحتفاظ بنتيجتها.", 404)

    def cancel(self, key, *, admin=False):
        with self.lock:
            job = self.jobs.get(key) if admin else self.get(key)
            if not job or (admin and job.done.is_set()):
                raise InvalidDocument("انتهت المهمة أو لم تعد موجودة.", 404)
            if job.done.is_set():
                self.jobs.pop(key, None)
                return {"id": key, "status": "removed"}
            job.cancelled.set()
            if job.future and job.future.cancel():
                job.state, job.code, job.error = "cancelled", 409, "أُلغيت المعالجة."
                self.finish(job)
            return {"id": key, "status": "cancelled" if job.done.is_set() else "cancelling"}

    def live(self):
        with self.lock:
            return [j.info(result=False) for j in self.jobs.values() if not j.done.is_set()]

    def stats(self):
        with closing(sqlite3.connect(self.db)) as db:
            db.row_factory = sqlite3.Row
            stats = dict(
                db.execute("""SELECT count(*) AS requests, count(CASE WHEN state='completed' THEN 1 END)
                AS succeeded, count(CASE WHEN state='failed' THEN 1 END) AS failed,
                coalesce(sum(pages),0) AS pages, round(avg(seconds),3) AS average_seconds,
                round(60.0*sum(pages)/nullif(sum(seconds),0),2) AS pages_per_minute FROM requests""").fetchone()
            )
            stats["recent"] = [
                dict(row)
                for row in db.execute(
                    """SELECT r.*, b.book_id FROM requests r LEFT JOIN request_books b USING(id)
                   ORDER BY r.rowid DESC LIMIT 12"""
                )
            ]
        with self.lock:
            live = self.live()
            stats.update(
                active=self.active,
                queued=sum(j["status"] == "queued" for j in live),
                jobs=live,
                models=[r.name for r in self.readers + self.busy_readers if r.name],
                model_loads=sum(r.loads for r in self.readers + self.busy_readers),
            )
        stats.update(
            ram_mb=round(psutil.Process().memory_info().rss / 1e6, 1),
            available_mb=round(psutil.virtual_memory().available / 1e6, 1),
        )
        return stats

    def close(self):
        with self.lock:
            self.stopping = True
            for job in self.jobs.values():
                job.cancelled.set()
        self.pool.shutdown(wait=True)
