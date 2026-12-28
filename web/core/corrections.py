"""Index committed revisions and publish a training set for train/reader.py."""

import hashlib
import io
import json
import os
import threading
from pathlib import Path
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

from web import config

from .book_manager import read_json, source_image
from .history import database, timestamp

_lock = threading.RLock()


def _write(path, content):
    temporary = path.with_suffix(f".{uuid4().hex}.tmp")
    try:
        temporary.write_bytes(content)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _sample(crop, text, original):
    from PIL import Image

    from waraqa.alphabet import DEFAULT_ALPHABET, normalize_label
    from waraqa.bidi import paragraph_base, visual_label
    from waraqa.ocr import preprocess

    label = normalize_label(" ".join(text.splitlines()))
    if not label:
        return None, None, "نص محذوف"
    if label == normalize_label(original):
        return None, None, "عودة للنص الأصلي"
    if not crop.size or min(crop.shape) < 4 or crop.max() - crop.min() < 10:
        return None, None, "قصاصة غير صالحة"
    visual = visual_label(label, paragraph_base(label))
    missing = set(visual).difference(DEFAULT_ALPHABET)
    if not visual or missing:
        return None, None, "رموز خارج أبجدية النموذج " + "".join(sorted(missing))
    # Match load_tsv_lines at the studio's default dimensions, including repeated CTC tokens.
    width = preprocess(crop, crop=True, line_height=64, max_width=2048).shape[1]
    steps = len(visual) + sum(a == b for a, b in zip(visual, visual[1:]))
    if (width + 3) // 4 < steps:
        return None, None, "الصورة أضيق من النص"
    buffer = io.BytesIO()
    Image.fromarray(crop).save(buffer, format="PNG")
    data = buffer.getvalue()
    name = "images/" + hashlib.sha256(data).hexdigest() + ".png"
    path = config.TRAINING_DIR / name
    if not path.exists():
        _write(path, data)
    return name, label, ""


def _items(page):
    for i, line in enumerate(page["lines"]):
        yield f"line-{i}", line["text"]
    for a, asset in enumerate(page.get("assets", [])):
        for r, row in enumerate(asset.get("cells", [])):
            for c, cell in enumerate(row):
                yield f"cell-{a}-{r}-{c}", cell


def _pages(directory, revision):
    folder = directory / revision / "pages"
    return directory / "original/pages" if revision == "exports" and not folder.is_dir() else folder


def _changes(directory, previous, revision):
    import numpy as np

    from waraqa.book.line_crop import line_crop
    from waraqa.book.page import Page

    for index, path in enumerate(sorted(_pages(directory, revision).glob("*.json")), 1):
        data = read_json(path)
        prior = dict(_items(read_json(_pages(directory, previous) / path.name)))
        changes = [(k, v) for k, v in _items(data) if k in prior and prior[k] != v]
        if not changes:
            continue
        original = dict(_items(read_json(_pages(directory, "exports") / path.name)))
        page = Page.from_dict(data)
        boxes = [line.box for line in page.lines]
        gray = None
        for item, new in changes:
            first = original.get(item, prior[item])
            box = None
            sample = (None, None, "خلية بلا إحداثيات سطر مستقلة")
            if item.startswith("line-"):
                box = boxes[int(item.split("-")[1])]
                x, y, u, v = box
                sample = (None, None, "إحداثيات غير صالحة")
                if 0 <= x < u <= page.width and 0 <= y < v <= page.height:
                    if gray is None:
                        gray = np.asarray(source_image(page).convert("L"))
                    sample = _sample(line_crop(gray, box, neighbors=boxes), new, first)
            yield (path.stem, page.page_number or index, item, json.dumps(box), prior[item], new, first, *sample)


def _chain(directory, current):
    """Follow published parent links. Older sessions predate links, so use complete earlier exports."""
    chain = []
    while current != "exports":
        if not current.startswith("revision-") or Path(current).name != current or current in chain:
            raise ValueError("تسلسل مراجعات غير صالح")
        folder = directory / current
        parent = folder / "parent.json"
        if not parent.exists():
            cutoff = (folder / "book.jsonl").stat().st_mtime_ns
            legacy = sorted(
                (
                    p
                    for p in directory.glob("revision-*")
                    if not (p / "parent.json").exists()
                    and (p / "pages").is_dir()
                    and all((p / name).is_file() for name in config.ARTIFACTS)
                    and (p / "book.jsonl").stat().st_mtime_ns <= cutoff
                ),
                key=lambda p: (p / "book.jsonl").stat().st_mtime_ns,
            )
            chain.append(current)
            chain.extend(p.name for p in reversed(legacy) if p.name != current)
            break
        chain.append(current)
        current = read_json(parent)["revision"]
    return ["exports", *reversed(chain)]


def _index(directory, record=None):
    info = read_json(directory / "studio.json")
    book, title = directory.name, info["title"]
    with database() as db:
        known = {r[0] for r in db.execute("SELECT revision FROM versions WHERE book=?", (book,))}
    if info["revision"] in known:
        return
    previous = None
    for revision in _chain(directory, info["revision"]):
        if revision not in known:
            output = directory / revision
            saved = timestamp((output / "book.jsonl").stat().st_mtime)
            updates = list(_changes(directory, previous, revision)) if previous else []
            with database() as db:
                if record and revision == info["revision"]:
                    operation = record.id
                else:
                    kind = "حفظ مراجعة" if previous else "قراءة ملف"
                    operation = db.execute(
                        "INSERT INTO operations(kind,started,finished,status,detail,output) VALUES(?,?,?,?,?,?)",
                        (kind, saved, saved, "مستوردة", title, str(output)),
                    ).lastrowid
                db.execute("INSERT INTO versions VALUES(?,?,?,?,?)", (book, revision, title, saved, operation))
                db.executemany(
                    """INSERT INTO edits(operation,page,number,item,box,old,new,original,image,label,reason)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                    ((operation, *row) for row in updates),
                )
                parent = output / "parent.json"
                if parent.is_file() and read_json(parent).get("requires_approval"):
                    db.execute(
                        "INSERT OR IGNORE INTO correction_reviews(edit,approved,changed) "
                        "SELECT id,0,? FROM edits WHERE operation=?",
                        (timestamp(), operation),
                    )
        previous = revision


def _publish():
    with database() as db:
        rows = db.execute("SELECT * FROM samples ORDER BY image").fetchall()
    folder = config.TRAINING_DIR
    labels, manifest = [], []
    for row in rows:
        if not (folder / row["image"]).is_file():
            raise FileNotFoundError(row["image"])
        labels.append(f"{row['image']}\t{row['label']}\n")
        data = {
            k: row[k] for k in ("image", "label", "original", "book", "revision", "number", "page", "item", "saved")
        }
        data["box"] = json.loads(row["box"])
        manifest.append(json.dumps(data, ensure_ascii=False) + "\n")
    _write(folder / "manifest.jsonl", "".join(manifest).encode("utf-8"))
    _write(folder / "labels.tsv", "".join(labels).encode("utf-8"))
    return len(rows)


def index_import(directory):
    """Index a single published book without rebuilding unrelated training labels."""
    from .history import initialize, private_dir

    with _lock:
        if not (private_dir() / "studio.sqlite3").is_file():
            initialize()
        _index(directory)


def sync_history(book=None, job=None):
    """Call only after committing studio.json. Startup retries any interrupted indexing."""
    with _lock:
        (config.TRAINING_DIR / "images").mkdir(parents=True, exist_ok=True)
        if book:
            _index(book.directory, job.record)
        else:
            for path in config.OUTPUT_DIR.glob("ocr-*/studio.json"):
                try:
                    _index(path.parent)
                except Exception as exc:
                    import logging

                    logging.exception("Cannot import %s: %s", path, exc)
        return _publish()


def record_book(book, job):
    job.record.output = book.output
    try:
        count = sync_history(book, job)
        job.append(f"\nأسطر التدريب الجاهزة في المكتبة: {count}\n")
    except Exception as exc:
        job.record.warning = f"تم حفظ الكتاب وتعذرت مزامنة سجل التصحيحات. {exc}"
        job.append(f"\n⚠ {job.record.warning}\n")


def training_zip():
    with _lock:
        if not _publish():
            raise ValueError("لا توجد تصحيحات صالحة للتدريب حتى الآن.")
        folder = config.TRAINING_DIR
        target = config.HISTORY_DIR / "corrections.zip"
        temporary = target.with_suffix(".tmp")
        with ZipFile(temporary, "w", ZIP_DEFLATED) as archive:
            for name in ("labels.tsv", "manifest.jsonl"):
                archive.write(folder / name, name)
            for row in (folder / "labels.tsv").read_text(encoding="utf8").splitlines():
                name = row.split("\t", 1)[0]
                archive.write(folder / name, name)
        os.replace(temporary, target)
        return str(target)


def review_samples(ids, approved, error_type=""):
    """Human approval is independent of draft and export publication."""
    if not ids:
        raise ValueError("اختر تصحيحاً أو أكثر.")
    exclusion = None
    if approved and (config.DATA_DIR / "benchmark_exclusions.bin.gz").is_file():
        from data.build_corpus import BenchmarkExclusionIndex

        exclusion = BenchmarkExclusionIndex.from_eval_dirs(
            [config.DATA_DIR / "eval"], digest_path=config.DATA_DIR / "benchmark_exclusions.bin.gz"
        )
    with _lock:
        with database() as db:
            for item in ids:
                row = db.execute("SELECT recency,image,reason,label FROM latest WHERE id=?", (int(item),)).fetchone()
                if row is None or row["recency"] != 1:
                    raise ValueError("اختر أحدث تصحيح للسطر.")
                if approved and (row["reason"] or not row["image"]):
                    raise ValueError("التصحيح غير صالح للتدريب.")
                if approved and exclusion and exclusion.matches_line(row["label"]):
                    raise ValueError("النص يطابق بصمات مرجعية محجوزة للتقييم.")
                db.execute(
                    """INSERT INTO correction_reviews(edit,approved,error_type,changed) VALUES(?,?,?,?)
                    ON CONFLICT(edit) DO UPDATE SET approved=excluded.approved,
                    error_type=excluded.error_type,changed=excluded.changed""",
                    (int(item), int(approved), error_type, timestamp()),
                )
        return _publish()
