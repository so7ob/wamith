"""Atomic page drafts stored separately from committed revisions and training samples."""

import json
import threading
from pathlib import Path
from uuid import uuid4

from .book_manager import LazyPages, apply_edits, read_json, write_json
from .library import book_directory, metadata, modify

_lock = threading.RLock()


def save_payload(payload):
    if not payload:
        return ""
    data = json.loads(payload)
    directory = book_directory(data["session"])
    info = read_json(directory / "studio.json")
    revision = data["revision"]
    page = data["page"]
    if Path(page).name != page or not page or Path(revision).name != revision:
        raise ValueError("مرجع الصفحة غير صالح.")
    edits = data.get("edits") or {}
    if not isinstance(edits, dict):
        raise ValueError("محتوى المسودة غير صالح.")

    def preserve(conflict):
        dest = directory / "drafts/conflicts"
        dest.mkdir(parents=True, exist_ok=True)
        write_json(dest / f"{page}-{uuid4().hex}.json", conflict)

    with _lock:
        if revision != info["revision"]:
            if edits:
                preserve(data)
                return "حُفظت المسودة المتعارضة لاسترجاعها يدوياً من محرر الكتاب."
            return "توجد مراجعة أحدث."
        cursor = data.get("cursor")
        if isinstance(cursor, dict) and isinstance(cursor.get("line"), str):
            positions = metadata(directory.name)["cursors"]
            positions[page] = {"line": cursor["line"], "offset": max(0, int(cursor.get("offset", 0)))}
            modify(directory.name, cursors=positions)
        if not edits:
            return "حُفظ موضع القراءة." if cursor else ""
        dest = directory / "drafts" / revision
        dest.mkdir(parents=True, exist_ok=True)
        path = dest / f"{page}.json"
        if path.is_file():
            prior = read_json(path)
            if prior.get("editor") != data.get("editor") and any(
                key in prior["edits"] and prior["edits"][key] != value for key, value in edits.items()
            ):
                preserve(prior)
            prior["edits"].update(edits)
            prior["editor"] = data.get("editor")
            data = prior
        write_json(path, data)
    return "تم حفظ مسودة الصفحة محلياً."


def conflict_choices(book):
    if not book:
        return []
    current = book.pages[book.current].name
    rows = []
    root = book.directory / "drafts"
    candidates = list((root / "conflicts").glob(f"{current}-*.json"))
    candidates.extend(p for p in root.glob(f"*/{current}.json") if p.parent.name != book.revision)
    for p in sorted(candidates, key=lambda f: f.stat().st_mtime, reverse=True):
        rows.append((f"{p.parent.name} · {p.name}", p.relative_to(root).as_posix()))
    return rows


def recover_conflict(book, key):
    if not book or not key:
        raise ValueError("اختر مسودة متعارضة.")
    root = (book.directory / "drafts").resolve()
    target = (root / key).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        raise ValueError("مرجع المسودة غير صالح.")
    data = read_json(target)
    if data["page"] != book.pages[book.current].name or data["session"] != book.directory.name:
        raise ValueError("المسودة تخص صفحة أخرى.")
    data["revision"] = book.revision
    payload = json.dumps(data, ensure_ascii=False)
    existing = root / book.revision / f"{data['page']}.json"
    if existing.is_file() and existing != target:
        dest = root / "conflicts"
        dest.mkdir(exist_ok=True)
        write_json(dest / f"{data['page']}-{uuid4().hex}.json", read_json(existing))
    apply_edits(book, payload)
    save_payload(payload)


def restore_current(book):
    page = book.pages[book.current]
    path = book.directory / "drafts" / book.revision / f"{page.name}.json"
    if path.is_file():
        apply_edits(book, json.dumps(read_json(path), ensure_ascii=False))


def restore_all(book):
    folder = book.directory / "drafts" / book.revision
    if not folder.is_dir():
        return
    current = book.current
    try:
        if isinstance(book.pages, LazyPages):
            indices = [i for i, p in enumerate(book.pages.paths) if (folder / p.name).is_file()]
        else:
            indices = [i for i, p in enumerate(book.pages) if (folder / f"{p.name}.json").is_file()]
        for i in indices:
            book.current = i
            restore_current(book)
    finally:
        book.current = current
