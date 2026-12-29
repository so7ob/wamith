import pytest
from sqlalchemy import select

from wamith_data import schema as t
from wamith_data.library import put
from wamith_data.recovery import results, resume
from wamith_data.storage import initialize


def test_pause_and_resume(users, c, tmp_path):
    org, actor, _, admin = users
    store = initialize(tmp_path / "storage")
    doc = store.upload(c, actor, "demo", b"original")
    m = put(c, t.model, org=org, name="sample", version="1", purpose="test")
    job = put(c, t.job, org=org, document=doc, token="sample", state="paused", model=m)
    for number in range(1, 5):
        page = put(c, t.page, org=org, document=doc, number=number)
        put(c, t.unit, org=org, document=doc, page=page, job=job, state="pending")
        if number == 1:
            rev = put(
                c,
                t.revision,
                org=org,
                document=doc,
                page=page,
                author=actor,
                body={"text": "مُصَحَّح"},
                token="correction",
                provenance="manual",
            )
    calls = []

    def process(n, model):
        assert model == m
        calls.append(n)
        return str(n).encode()

    with pytest.raises(PermissionError):
        resume(c, store, admin, job, process)
    assert resume(c, store, actor, job, process, 2) == [1, 2]
    assert results(c, store, actor, job) == {1: b"1", 2: b"2"}
    assert resume(c, store, actor, job, process) == [3, 4]
    assert not resume(c, store, actor, job, process)
    assert calls == [1, 2, 3, 4]
    assert (
        c.scalar(select(t.revision.c.body).where(t.revision.c.id == rev))["text"]
        == "مُصَحَّح"
    )
    assert c.scalar(select(t.job.c.state).where(t.job.c.id == job)) == "complete"


def test_api_reconciliation_preserves_ties(tmp_path):
    import json
    import sqlite3

    from wamith_data.legacy import code, scan

    folder = tmp_path / "dbs" / "v2-dev"
    folder.mkdir(parents=True)
    for name in ("left", "right"):
        book = tmp_path / "books" / name
        book.mkdir(parents=True)
        (book / "studio.json").write_text(
            json.dumps({"count": 1, "source": "shared.png", "revision": "exports"})
        )
        (book / "shared.png").write_bytes(name.encode())
        page = book / "original" / "pages"
        page.mkdir(parents=True)
        (page / "p0001.json").write_text('{"lines":[]}')
    c = sqlite3.connect(folder / "stats.sqlite3")
    c.executescript("""
      CREATE TABLE requests (id integer);
      CREATE TABLE request_books (id integer, book_id text);
      INSERT INTO requests VALUES(1),(2),(3);
      INSERT INTO request_books VALUES(1,'left'),(2,'left'),(2,'right');
    """)
    c.close()
    rows = [r for r in scan(tmp_path)["items"] if r["group"] == "requests"]
    assert [r["status"] for r in rows] == ["matched", "ambiguous", "missing"]
    assert rows[0]["book_key"] == code(["books", "left"])
    assert all("book_key" not in r for r in rows[1:])
