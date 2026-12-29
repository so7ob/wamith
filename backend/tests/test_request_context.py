import sqlite3
from sqlalchemy import select
from wamith_data import schema as t
from wamith_data.legacy import scan
from wamith_data.transfer import apply
from test_page_identity import sample, target


def requests(root, folder, links=()):
    base = root / "dbs" / folder
    base.mkdir(parents=True)
    c = sqlite3.connect(base / "test.sqlite3")
    c.executescript(
        "CREATE TABLE requests(id INTEGER); INSERT INTO requests VALUES(123); CREATE TABLE request_books(id INTEGER,book_id TEXT);"
    )
    c.executemany("INSERT INTO request_books VALUES(123,?)", [(v,) for v in links])
    c.commit()
    c.close()


def test_backup_first(tmp_path, monkeypatch, db):
    root = tmp_path / "input"
    sample(root, ())
    requests(root, "v2-dev", ["demo"])
    dev = lambda: [
        x
        for x in scan(root)["items"]
        if x["group"] == "requests" and x["scope"] == "development"
    ][0]
    assert dev()["status"] == "matched"
    requests(root, "backup")
    assert dev()["status"] == "matched"
    org = target(db, monkeypatch, tmp_path)
    plan = scan(root)
    for _ in range(2):
        apply(root, plan["fingerprint"], org)
        with db.connect() as c:
            doc = c.scalar(select(t.document.c.id).where(t.document.c.org == org))
            source = c.scalar(
                select(t.source.c.id).where(
                    t.source.c.org == org, t.source.c.source_key == dev()["key"]
                )
            )
            assert c.execute(
                select(
                    t.request.c.source, t.request.c.status, t.request.c.document
                ).where(t.request.c.org == org)
            ).all() == [(source, "matched", doc)]


def test_order_scopes_and_uncertainty(tmp_path, db, monkeypatch):
    from wamith_data import legacy

    root = tmp_path / "source"
    sample(root, ())
    for path, links in [
        ("a/backup", []),
        ("b/backup", ["demo"]),
        ("fixtures", ["demo"]),
        ("alpha/v2-dev", ["demo"]),
        ("beta/v2-dev", ["demo", "other"]),
        ("gamma/v2-dev", []),
        ("eta/v2-dev", ["absent"]),
    ]:
        requests(root, path, links)
    file = root / "dbs/alpha/v2-dev/test.sqlite3"
    with sqlite3.connect(file) as c:
        c.executescript(
            "CREATE TABLE another(id INTEGER); INSERT INTO another VALUES(123)"
        )
    plan = scan(root)
    sources = list(legacy.databases(root / "dbs"))
    monkeypatch.setattr(legacy, "databases", lambda _: reversed(sources))
    assert scan(root) == plan
    assert (
        next(x for x in plan["items"] if x["group"] == "another")["status"]
        == "unknown_owner"
    )
    org = target(db, monkeypatch, tmp_path)
    for _ in range(2):
        apply(root, plan["fingerprint"], org)
        with db.connect() as c:
            rows = c.execute(select(t.request).where(t.request.c.org == org)).all()
            assert sorted(r.status for r in rows) == [
                "ambiguous",
                "matched",
                "missing",
                "missing",
            ]
            assert len({r.source for r in rows}) == 4
            for r in rows:
                match = c.execute(
                    select(t.match).where(t.match.c.source == r.source)
                ).one()
                assert match.document == r.document
                assert bool(match.document) == (r.status == "matched")
    monkeypatch.undo()
    (root / "dbs/a").rename(root / "dbs/zz")
    (root / "dbs/alpha").rename(root / "dbs/renamed")

    def decisions(plan):
        return sorted(
            (x["group"], x.get("scope", ""), x["status"], x.get("book_key", ""))
            for x in plan["items"]
        )

    assert decisions(scan(root)) == decisions(plan)


def test_conflicting_and_retained(tmp_path, monkeypatch, db):
    root = tmp_path / "input"
    sample(root, ())
    requests(root, "v2-dev", ["demo"])
    file = root / "dbs/v2-dev/test.sqlite3"
    with sqlite3.connect(file) as c:
        c.execute("ALTER TABLE requests ADD COLUMN book_id TEXT DEFAULT 'other'")
    assert (
        next(i for i in scan(root)["items"] if i["group"] == "requests")["status"]
        == "conflict"
    )
    with sqlite3.connect(file) as c:
        c.execute("UPDATE requests SET book_id='demo'")
    org = target(db, monkeypatch, tmp_path)
    plan = scan(root)
    apply(root, plan["fingerprint"], org)
    with db.begin() as c:
        r = c.execute(select(t.request).where(t.request.c.org == org)).one()
        c.execute(
            t.request.update()
            .where(t.request.c.id == r.id)
            .values(document=None, status="duplicate")
        )
        c.execute(
            t.match.update()
            .where(t.match.c.source == r.source)
            .values(document=None, classification="duplicate")
        )
    for _ in range(2):
        apply(root, plan["fingerprint"], org)
        with db.connect() as c:
            assert c.execute(select(t.request).where(t.request.c.org == org)).one() == r
            fixed = c.execute(select(t.match).where(t.match.c.source == r.source)).one()
            assert fixed.document == r.document and len(fixed.evidence["history"]) == 1
