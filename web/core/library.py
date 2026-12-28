"""Local library metadata. Old book manifests remain readable."""

import html
import threading
from datetime import datetime
from pathlib import Path

from web import config

from .book_manager import read_json, write_json
from .history import database, timestamp
from .visual_renderer import file_url

_lock = threading.RLock()
PAGE_STATES = (
    "لم تبدأ",
    "تمت القراءة الآلية",
    "تحتاج مراجعة",
    "قيد المراجعة",
    "تمت المراجعة",
    "معتمدة",
    "تحتاج إعادة معالجة",
)


def book_directory(key):
    if not key or Path(key).name != key or not key.startswith("ocr-"):
        raise ValueError("اختر كتاباً صالحاً.")
    directory = config.OUTPUT_DIR / key
    if not (directory / "studio.json").is_file():
        raise ValueError("الكتاب غير موجود.")
    return directory


def metadata(key):
    directory = book_directory(key)
    path = directory / "library.json"
    base = {
        "author": "",
        "category": "",
        "tags": "",
        "favorite": False,
        "status": "active",
        "opened": "",
        "approved": [],
        "reviewed": [],
        "page_states": {},
        "cursors": {},
        "model": "",
    }
    if path.is_file():
        base.update(read_json(path))
    return base


def modify(key, **changes):
    with _lock:
        data = metadata(key)
        data.update(changes)
        write_json(book_directory(key) / "library.json", data)
    return data


def mark_open(key):
    return modify(key, opened=timestamp())


def set_page_state(key, page, status, revision):
    if status not in PAGE_STATES:
        raise ValueError("حالة الصفحة غير صالحة.")
    with _lock:
        info = read_json(book_directory(key) / "studio.json")
        if revision != info["revision"]:
            raise ValueError("حُفظت مراجعة أحدث. أعد فتح الكتاب قبل اعتماد الصفحة.")
        data = metadata(key)
        states = data["page_states"]
        states[page] = {"status": status, "revision": revision, "changed": timestamp()}
        approved = set(data["approved"])
        reviewed = set(data["reviewed"])
        approved.discard(page)
        reviewed.discard(page)
        if status == "معتمدة":
            approved.add(page)
        if status in ("معتمدة", "تمت المراجعة"):
            reviewed.add(page)
        return modify(key, page_states=states, approved=sorted(approved), reviewed=sorted(reviewed))


def page_status(data, page):
    return (
        "معتمدة" if page in data["approved"] else data["page_states"].get(page, {}).get("status", "تمت القراءة الآلية")
    )


def entries():
    counts = {}
    try:
        with database() as db:
            counts = {
                r[0]: (r[1], r[2])
                for r in db.execute(
                    "SELECT book, count(DISTINCT revision), count(edits.id) "
                    "FROM versions LEFT JOIN edits USING(operation) GROUP BY book"
                )
            }
    except Exception:
        pass
    rows = []
    for p in config.OUTPUT_DIR.glob("ocr-*/studio.json"):
        try:
            info = read_json(p)
            m = metadata(p.parent.name)
            source = p.parent / Path(info["source"]).name
            cover = next(iter(sorted((p.parent / "previews").glob("*-thumb.jpg"))), None)
            if cover is None:
                cover = next(iter(sorted((p.parent / "previews").glob("*-display.jpg"))), None)
            if cover is None:
                cover = next(iter(sorted((p.parent / "previews").glob("*.jpg"))), None)
            count = int(info["count"])
            approved = len(set(m["approved"]))
            revisions, corrections = counts.get(p.parent.name, (0, 0))
            rows.append(
                {
                    **info,
                    **m,
                    "id": p.parent.name,
                    "size": source.stat().st_size if source.is_file() else 0,
                    "type": source.suffix.lstrip(".").upper(),
                    "available": source.is_file(),
                    "added": datetime.fromtimestamp(p.parent.stat().st_ctime).isoformat(timespec="minutes"),
                    "modified": datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec="minutes"),
                    "cover": str(cover) if cover else "",
                    "progress": round(100 * approved / max(1, count)),
                    "revisions": revisions,
                    "corrections": corrections,
                }
            )
        except (ValueError, OSError, KeyError, TypeError):
            continue
    return sorted(rows, key=lambda r: r["opened"] or r["modified"], reverse=True)


def filtered(query="", status="active", sort="recent", category="", favorite=False):
    items = []
    for row in entries():
        haystack = " ".join(str(row[k]) for k in ("title", "author", "category", "tags", "id", "source"))
        if query.casefold() not in haystack.casefold() or (status != "all" and row["status"] != status):
            continue
        if category.strip() and category.casefold() not in row["category"].casefold():
            continue
        if favorite and not row["favorite"]:
            continue
        items.append(row)
    if sort == "title":
        items.sort(key=lambda r: r["title"].casefold())
    elif sort == "pages":
        items.sort(key=lambda r: r["count"], reverse=True)
    return items


def choices(items):
    return [(f"{r['title']} · {r['count']} ص · {r['id']}", r["id"]) for r in items]


def cards(items, grid=True):
    def esc(v):
        return html.escape(str(v), quote=True)

    if not items:
        return '<p class="studio-empty">لا توجد كتب مطابقة. غيّر البحث أو أضف كتاباً.</p>'
    parts = []
    for r in items:
        cover = (
            f'<img loading="lazy" src="{esc(file_url(r["cover"]))}" alt="غلاف مصغر">'
            if r["cover"]
            else '<div class="v2-cover-empty">ورقة</div>'
        )
        title = f"{esc(r['title'])} {'★' if r['favorite'] else ''}"
        detail = f"{esc(r['id'])} · {r['count']} صفحة · موضع {r['current'] + 1} · {r['progress']}% معتمدة"
        if grid:
            parts.append(
                f'<article class="v2-card">{cover}<div><h3>{title}</h3><small>{detail}</small>'
                f"<p>{esc(r['author'] or 'مؤلف غير محدد')}</p>"
                f'<button type="button" data-book-key="{esc(r["id"])}">اختيار الكتاب</button></div></article>'
            )
        else:
            parts.append(
                f"<tr><td>{title}</td><td>{detail}</td><td>{esc(r['category'])}</td>"
                f"<td>{r['corrections']}</td><td>"
                f'<button type="button" data-book-key="{esc(r["id"])}">اختيار</button></td></tr>'
            )
    if grid:
        return '<div class="v2-grid">' + "".join(parts) + "</div>"
    return (
        '<div class="history-table"><table><thead><tr><th>العنوان</th><th>الكتاب</th>'
        "<th>التصنيف</th><th>التصحيحات</th><th>الإجراء</th></tr></thead><tbody>"
        + "".join(parts)
        + "</tbody></table></div>"
    )
