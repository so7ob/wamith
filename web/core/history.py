"""Durable local operations, complete UTF-8 logs and immutable edit history."""

import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone

from web import config

_LOCK = threading.RLock()

_SCHEMA = """
CREATE TABLE IF NOT EXISTS operations (
    id INTEGER PRIMARY KEY, kind TEXT NOT NULL, started TEXT NOT NULL, finished TEXT,
    status TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '', output TEXT NOT NULL DEFAULT '',
    error TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS versions (
    book TEXT NOT NULL, revision TEXT NOT NULL, title TEXT NOT NULL, saved TEXT NOT NULL,
    operation INTEGER NOT NULL UNIQUE REFERENCES operations(id), PRIMARY KEY(book,revision)
);
CREATE TABLE IF NOT EXISTS edits (
    id INTEGER PRIMARY KEY, operation INTEGER NOT NULL REFERENCES versions(operation),
    page TEXT NOT NULL, number INTEGER NOT NULL, item TEXT NOT NULL, box TEXT,
    old TEXT NOT NULL, new TEXT NOT NULL, original TEXT NOT NULL,
    image TEXT, label TEXT, reason TEXT NOT NULL,
    UNIQUE(operation,page,item)
);
CREATE INDEX IF NOT EXISTS by_time ON operations(started DESC);
CREATE TABLE IF NOT EXISTS job_progress (
    operation INTEGER PRIMARY KEY REFERENCES operations(id), total INTEGER, completed INTEGER NOT NULL DEFAULT 0,
    current_page TEXT NOT NULL DEFAULT '', model TEXT NOT NULL DEFAULT '', arguments TEXT NOT NULL DEFAULT '',
    changed TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS correction_reviews (
    edit INTEGER PRIMARY KEY REFERENCES edits(id) ON DELETE CASCADE, approved INTEGER NOT NULL DEFAULT 0,
    error_type TEXT NOT NULL DEFAULT '', changed TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS model_releases (
    name TEXT PRIMARY KEY COLLATE NOCASE, family TEXT NOT NULL COLLATE NOCASE,
    serial INTEGER NOT NULL, saved TEXT NOT NULL, operation INTEGER, parent TEXT,
    manifest TEXT NOT NULL, UNIQUE(family,serial)
);
CREATE VIEW IF NOT EXISTS latest AS
    SELECT e.*,v.book,v.title,v.revision,v.saved,
    row_number() OVER(PARTITION BY v.book,e.page,e.item ORDER BY v.saved DESC,e.id DESC) AS recency
    FROM edits e JOIN versions v USING(operation);
DROP VIEW IF EXISTS samples;
CREATE VIEW samples AS
    SELECT * FROM (
        SELECT *,row_number() OVER(PARTITION BY image ORDER BY saved DESC,id DESC) AS priority
        FROM latest WHERE recency=1 AND image IS NOT NULL AND reason=''
        AND NOT EXISTS (SELECT 1 FROM correction_reviews c WHERE c.edit=latest.id AND c.approved=0)
    ) WHERE priority=1;
"""


def timestamp(seconds=None):
    stamp = datetime.now(timezone.utc) if seconds is None else datetime.fromtimestamp(seconds, timezone.utc)
    return stamp.isoformat(timespec="microseconds")


def private_dir():
    return config.HISTORY_DIR / "private"


def log_path(operation):
    return private_dir() / "logs" / f"{int(operation):08d}.log"


@contextmanager
def database():
    # Connections belong to the calling Gradio worker thread.
    db = sqlite3.connect(private_dir() / "studio.sqlite3", timeout=30)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys=ON")
        with db:
            yield db
    finally:
        db.close()


def initialize(*, recover=False):
    with _LOCK:
        (private_dir() / "logs").mkdir(parents=True, exist_ok=True)
        with database() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(_SCHEMA)
            if recover:
                db.execute(
                    "UPDATE operations SET status='انقطعت',finished=? WHERE status IN ('جارية','في الانتظار')",
                    (timestamp(),),
                )


class Operation:
    def __init__(self, kind, detail=""):
        self.kind = kind
        self.detail = str(detail or "")
        self.output = ""
        self.id = None
        self.stream = None
        self.warning = ""

    def start(self):
        if not (private_dir() / "studio.sqlite3").exists():
            initialize()
        with database() as db:
            if self.id is None:
                self.id = db.execute(
                    "INSERT INTO operations(kind,started,status,detail) VALUES (?,?,?,?)",
                    (self.kind, timestamp(), "جارية", self.detail),
                ).lastrowid
            else:
                changed = db.execute(
                    "UPDATE operations SET started=?,status='جارية' WHERE id=? AND status='في الانتظار'",
                    (timestamp(), self.id),
                ).rowcount
                if not changed:
                    raise InterruptedError("أُلغيت المهمة قبل بدء التنفيذ.")
            self.stream = log_path(self.id).open("a", encoding="utf-8")

    def write(self, text):
        if self.stream is not None:
            self.stream.write(text)
            self.stream.flush()

    def finish(self, exc, stopped):
        status = "أُوقفت" if stopped else "فشلت" if exc else "تنبيه" if self.warning else "اكتملت"
        error = str(exc or self.warning)
        try:
            if error:
                self.write(f"\n{error}\n")
            with database() as db:
                db.execute(
                    "UPDATE operations SET finished=?,status=?,output=?,error=? WHERE id=?",
                    (timestamp(), status, str(self.output), error, self.id),
                )
        finally:
            if self.stream is not None:
                self.stream.close()
                self.stream = None


def operation_log(operation):
    if not operation:
        return ""
    with database() as db:
        row = db.execute("SELECT * FROM operations WHERE id=?", (int(operation),)).fetchone()
    if not row:
        return ""
    path = log_path(operation)
    content = ""
    if path.is_file():
        with path.open("rb") as stream:
            stream.seek(max(0, path.stat().st_size - 100_000))
            content = stream.read().decode("utf-8", errors="replace")
    return "\n".join(
        filter(None, [row["detail"], row["output"], content or row["error"] or "لا يتوفر سجل طرفية قديم."])
    )


def job_progress(operation, *, total=None, completed=0, current="", model="", arguments=""):
    with database() as db:
        db.execute(
            """INSERT INTO job_progress(operation,total,completed,current_page,model,arguments,changed)
            VALUES(?,?,?,?,?,?,?) ON CONFLICT(operation) DO UPDATE SET completed=excluded.completed,
            current_page=excluded.current_page,changed=excluded.changed,
            total=coalesce(excluded.total,job_progress.total),model=excluded.model,arguments=excluded.arguments""",
            (operation, total, completed, current, model, arguments, timestamp()),
        )
