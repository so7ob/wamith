"""Read-only discovery. No target, database URL or credentials required."""

import json
import re
import sqlite3
from collections import Counter
from pathlib import Path, PureWindowsPath

from .storage import digest


def encode(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=lambda x: {"bytes": x.hex()},
    ).encode()


def code(value):
    return digest(encode(value))


def win(path):
    return bool(re.search(r"[A-Za-z]:[\\/]", path or ""))


def local(base, name):
    if not name or name in (".", "..") or "/" in name or "\\" in name or ":" in name:
        raise ValueError("unsafe member")
    result = base / name
    if result.is_symlink():
        raise ValueError("unexpected symlink")
    return result


def api_link(explicit, candidates, known):
    choices = set(candidates) & set(known)
    if explicit:
        if explicit not in known:
            return "missing", None
        if choices and explicit not in choices:
            return "conflict", None
        return "matched", explicit
    if len(choices) > 1:
        return "ambiguous", None
    if not choices:
        return "missing", None
    return "matched", choices.pop()


class Book:
    """Metadata only until a page is requested. Never follow stored absolute paths."""

    def __init__(self, path):
        self.path = path
        self.info = json.loads(local(path, "studio.json").read_bytes())
        self.original = local(path, PureWindowsPath(self.info["source"]).name)
        self.count = int(self.info["count"])
        if not 0 < self.count <= 100000:
            raise ValueError("count")
        self.initial = local(local(path, "original"), "pages")
        self.current = local(local(path, self.info["revision"]), "pages")
        manifest = local(path / "original", "manifest.json")
        self.names = (
            [row["id"] for row in json.loads(manifest.read_bytes())["pages"]]
            if manifest.exists()
            else list(self.info.get("page_index", {}))
        )
        if not self.names:
            self.names = [p.stem for p in sorted(self.initial.glob("*.json"))]
        self.loaded = 0

    def page(self, n):
        if not self.original.is_file():
            raise FileNotFoundError("no original")
        if not 1 <= n <= self.count:
            raise IndexError(n)
        name = (self.names[n - 1] if n <= len(self.names) else f"p{n:04d}") + ".json"

        def read(directory):
            path = local(directory, name)
            return json.loads(path.read_bytes()) if path.is_file() else None

        initial, current = read(self.initial), read(self.current)
        self.loaded += 1
        confidence = read(local(self.path, "original.confidence")) or []
        return initial, current, confidence

    def files(self):
        for p in sorted(self.path.rglob("*")):
            if p.is_symlink():
                raise ValueError("unsafe source")
            if p.is_file():
                yield p

    def fingerprint(self):
        return code(
            [
                (p.relative_to(self.path).as_posix(), digest(p.read_bytes()))
                for p in self.files()
            ]
        )


def databases(root):
    for path in sorted(root.rglob("*.sqlite3")):
        parts = path.relative_to(root).parts
        scope = (
            "fixture"
            if "fixtures" in parts
            else "backup"
            if any("backup" in x for x in parts)
            else "development"
            if "v2-dev" in parts
            else "legacy"
        )
        yield scope, path


def database_rows(path):
    c = sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)
    c.row_factory = sqlite3.Row
    try:
        c.execute("PRAGMA trusted_schema=OFF")
        if (
            c.execute("PRAGMA integrity_check").fetchone()[0] != "ok"
            or c.execute("PRAGMA foreign_key_check").fetchone()
        ):
            raise ValueError("source integrity")
        for (table,) in c.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ):
            if not re.fullmatch("[a-z_]+", table):
                raise ValueError("table")
            for row in c.execute(
                'SELECT rowid AS source_row,* FROM "' + table + '" ORDER BY rowid'
            ):
                yield table, dict(row)
    finally:
        c.close()


def scan(root):
    root = Path(root).resolve(strict=True)
    if any(p.is_symlink() for p in root.rglob("*")):
        raise ValueError("unsafe input tree")
    rows = []
    counts = Counter()
    dbs = []
    seen = set()

    def record(group, key, h, status, why, **details):
        rows.append(
            dict(
                group=group,
                key=code([group, key]),
                digest=h,
                status=status,
                reason=why,
                **details,
            )
        )

    books = {}
    for manifest in sorted((root / "books").glob("*/studio.json")):
        b = Book(manifest.parent)
        counts["books"] += 1
        h = b.fingerprint()
        if not b.original.is_file():
            status = "missing"
            reason = "source absent"
            counts["missing"] += 1
        else:
            source = digest(b.original.read_bytes())
            counts["opened"] += 1
            status = "unknown_owner"
            reason = "no verified identity"
            for n in range(1, b.count + 1):
                first, current, _ = b.page(n)
                counts["pages"] += 1
                if first is None:
                    counts["missing_json"] += 1
                if current is None:
                    counts["fallback"] += 1
                stored = ((first or {}).get("source") or {}).get("sha256")
                if stored:
                    if stored != source:
                        status = "conflict"
                        reason = "original hash mismatch"
                    else:
                        counts["verified_pdf"] += 1
            if status == "unknown_owner":
                books[b.path.name] = h
        record("books", b.path.name, h, status, reason, pages=b.count)
    for scope, path in databases(root / "dbs"):
        counts["sqlite"] += 1
        key = path.relative_to(root).as_posix()
        raw = list(database_rows(path))
        dbs.append(
            dict(
                scope=scope,
                key=code(key),
                digest=digest(path.read_bytes()),
                tables=dict(Counter(k for k, v in raw)),
            )
        )
        links = {}
        for group, entry in raw:
            if group == "request_books":
                links.setdefault(entry["id"], set()).add(entry["book_id"])
        for table, row in raw:
            h = code(row)
            target = None
            status = "unknown_owner"
            reason = "no verified owner"
            if scope == "fixture":
                status = "test"
                reason = "isolated fixture"
            elif h in seen:
                status = "duplicate"
                reason = "identical content and source row"
            elif scope == "backup":
                status = "archived"
                reason = "backup only"
            elif table == "requests":
                references = links.get(row["id"], set())
                if len(references) > 1:
                    status = "ambiguous"
                else:
                    status, target = api_link(next(iter(references), None), [], books)
                reason = "trusted reference" if target else "no trusted book link"
            if scope != "fixture":
                seen.add(h)
            if scope == "development":
                if table == "operations":
                    counts["operations"] += 1
                    counts["windows_outputs"] += int(win(row["output"]))
                if table == "job_progress" and row["arguments"]:
                    counts["windows_inputs"] += int(
                        win(json.loads(row["arguments"])[0])
                    )
            record(
                table,
                [key, row["source_row"]],
                h,
                status,
                reason,
                scope=scope,
                db=code(key),
                **({"book_key": code(["books", target])} if target else {}),
            )
    summary = dict(counts)
    summary["items"] = len(rows)
    summary["classifications"] = dict(Counter(v["status"] for v in rows))
    return dict(
        summary=summary, databases=dbs, items=rows, fingerprint=code([dbs, rows])
    )


def arabic(plan):
    s = plan["summary"]
    return "\n".join(
        [
            "# 120 · محاكاة ترحيل الأصول",
            "قراءة فقط · لم يُكتب شيء في الهدف.",
            f"إجمالي عناصر X20 · {s['items']}",
            f"كتب متاحة · {s.get('opened', 0)} من {s.get('books', 0)}",
            f"قواعد SQLite · {s.get('sqlite', 0)}",
            *[f"- {k} · {v}" for k, v in s["classifications"].items()],
        ]
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("directory")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    plan = scan(args.directory)
    print(encode(plan).decode() if args.json else arabic(plan))
