"""Read-only reconciliation of Studio operations and the local API request log."""

import logging
import re
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import datetime
from pathlib import Path

from .book_manager import read_json
from .history import database, private_dir
from .library import book_directory, metadata

_UUID = re.compile(r"^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}_", re.I)
_SELECT = """SELECT o.*,j.total,j.completed,j.model,v.book,v.revision,v.saved
FROM operations o LEFT JOIN job_progress j ON j.operation=o.id
LEFT JOIN versions v ON v.operation=o.id"""


def _api_requests():
    path = private_dir() / "api/stats.sqlite3"
    if not path.is_file():
        return []
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.3)) as db:
            db.row_factory = sqlite3.Row
            linked = db.execute("SELECT 1 FROM sqlite_master WHERE name='request_books'").fetchone()
            columns = "b.book_id" if linked else "NULL AS book_id"
            join = "LEFT JOIN request_books b USING(id)" if linked else ""
            return db.execute(
                f"SELECT r.*, {columns} FROM requests r {join} WHERE r.state='completed' AND r.code=200"
            ).fetchall()
    except sqlite3.Error:
        logging.getLogger("waraqa.reader").warning("API history unavailable", exc_info=True)
        return []


def _saved_book(row):
    """Only inspect the indexed revision. Never run OCR or open all page payloads."""
    directory = book_directory(row["book"])
    info = read_json(directory / "studio.json")
    revision = row["revision"]
    if Path(revision).name != revision or not (revision == "exports" or revision.startswith("revision-")):
        raise ValueError("Invalid revision")
    output = directory / revision
    source = directory / Path(info["source"]).name
    count = int(info["count"])
    pages = {p.stem for p in (output / "pages").glob("*.json") if p.is_file()}
    expected = info.get("page_index", {})
    complete = (
        count > 0
        and len(pages) == count
        and (not expected or pages == expected.keys())
        and all((output / name).is_file() for name in ("book.jsonl", "book.txt", "book.html"))
    )
    title = _UUID.sub("", row["detail"])
    if title.startswith("pdf-p-classtruncatedtext-"):
        title = f"ملف PDF · {count} صفحة"
    return {
        "title": title,
        "output_dir": output,
        "source": source,
        "total": count,
        "completed": len(pages),
        "model": row["model"] or metadata(row["book"])["model"],
        "complete": complete,
    }


def _legacy_matches(books, requests):
    """Infer only unique matches. A timestamp alone cannot identify an API request."""
    candidates = {}
    for book in books:
        if book["revision"] != "exports" or not book["source"].is_file():
            continue
        saved = datetime.fromisoformat(book["saved"]).timestamp()
        copied = book["source"].stat().st_mtime
        if not 0 <= saved - copied <= 60:
            continue
        candidates[book["book"]] = [
            request
            for request in requests
            if not request["book_id"]
            and request["pages"] == book["total"]
            and request["model"] == book["model"]
            and saved - 1 <= request["stamp"] <= saved + 30
            and request["stamp"] - request["seconds"] <= copied + 1
        ]
    uses = Counter(request["id"] for matches in candidates.values() for request in matches)
    return {key: matches[0] for key, matches in candidates.items() if len(matches) == 1 and uses[matches[0]["id"]] == 1}


def task_records(limit=100, operation=None, *, imported_only=False):
    where = "WHERE o.id=?" if operation is not None else ""
    params = (int(operation), limit) if where else (limit,)
    if imported_only:
        where = "WHERE o.status='مستوردة'"
    with database() as db:
        rows = db.execute(f"{_SELECT} {where} ORDER BY o.id DESC LIMIT ?", params).fetchall()
        imported = db.execute(f"{_SELECT} WHERE o.status='مستوردة' AND v.revision='exports'").fetchall()
    records = {r["id"]: dict(r, title=r["detail"], request=None, inferred=False) for r in rows}
    requests = _api_requests()
    linked = {r["book_id"]: r for r in requests if r["book_id"]}
    legacy = []
    has_legacy = any(not r["book_id"] for r in requests)
    for row in (*rows, *imported):
        if not row["book"] or row["id"] in records and "complete" in records[row["id"]]:
            continue
        if row["id"] not in records and (not has_legacy or row["book"] in linked):
            continue
        try:
            book = dict(row, **_saved_book(row))
            if row["id"] in records:
                records[row["id"]].update(book)
            if row["status"] == "مستوردة" and row["book"] not in linked:
                legacy.append(book)
        except (OSError, ValueError, TypeError, KeyError):
            if row["id"] in records:
                records[row["id"]]["complete"] = False
    matches = _legacy_matches(legacy, requests)
    for row in records.values():
        if row["status"] != "مستوردة":
            continue
        request = linked.get(row["book"]) or matches.get(row["book"])
        if request and row["revision"] == "exports":
            row.update(request=request, inferred=not request["book_id"], kind="قراءة API")
            if row.get("complete") and request["pages"] == row["total"]:
                row["status"] = "اكتملت"
            else:
                row["status"] = "نتيجة ناقصة"
        elif row.get("complete") is False:
            row["status"] = "نتيجة ناقصة"
    return list(records.values())
