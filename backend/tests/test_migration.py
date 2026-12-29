import json
import sqlite3

import pytest

from wamith_data.legacy import Book, api_link, scan
from wamith_data.transfer import apply


def test_api_link():
    known = {"one", "two"}
    assert api_link("two", known, known) == ("matched", "two")
    assert api_link(None, known, known) == ("ambiguous", None)
    assert api_link(None, [], known) == ("missing", None)
    assert api_link("one", ["two"], known) == ("conflict", None)
    assert api_link("gone", ["two"], known) == ("missing", None)


def test_lazy(tmp_path):
    path = tmp_path / "books" / "sample"
    folder = path / "original" / "pages"
    folder.mkdir(parents=True)
    (path / "studio.json").write_text(
        json.dumps(dict(count=2, source="book.png", revision="exports"))
    )
    original = path / "book.png"
    original.write_bytes(b"fixture")
    for n in [1, 2]:
        (folder / f"p{n:04d}.json").write_text('{"lines":[]}')
    book = Book(path)
    assert book.loaded == 0
    assert book.page(2)[:2] == ({"lines": []}, None)
    assert book.loaded == 1
    (folder / "p0001.json").unlink()
    assert book.page(1)[:2] == (None, None)
    original.unlink()
    with pytest.raises(FileNotFoundError):
        book.page(1)
    assert scan(tmp_path)["summary"]["missing"] == 1


def test_simulation(tmp_path, monkeypatch):
    base = tmp_path / "dbs" / "v2-dev"
    base.mkdir(parents=True)
    file = base / "sample.sqlite3"
    c = sqlite3.connect(file)
    c.execute("CREATE TABLE operations (output TEXT)")
    c.execute("INSERT INTO operations VALUES (?)", ("D:/legacy",))
    c.commit()
    c.close()
    before = file.read_bytes()
    monkeypatch.delenv("WAMITH_LAB", raising=False)
    plan = scan(tmp_path)
    assert plan["summary"]["windows_outputs"] == 1
    assert plan == scan(tmp_path)
    with pytest.raises(ValueError):
        apply(tmp_path, "incorrect", "sample")
    assert file.read_bytes() == before


def test_book_contents(c, users, tmp_path):
    from PIL import Image
    from sqlalchemy import select

    from wamith_data import schema as t
    from wamith_data.library import library, put
    from wamith_data.storage import initialize
    from wamith_data.transfer import import_book

    org, a, _, _ = users
    path = tmp_path / "source"
    folder = path / "original" / "pages"
    folder.mkdir(parents=True)
    (path / "studio.json").write_text(
        json.dumps(
            dict(title="كتاب", count=1, source="book.png", revision="revision-1")
        )
    )
    Image.new("RGB", (42, 50)).save(path / "book.png")
    page = dict(
        width=42, height=50, order=[0], lines=[dict(box=[1, 1, 40, 30], text="أصل")]
    )
    (folder / "p0001.json").write_text(json.dumps(page))
    current = path / "revision-1" / "pages"
    current.mkdir(parents=True)
    page["lines"][0]["text"] = "تصحيح"
    (current / "p0001.json").write_text(json.dumps(page))
    store = initialize(tmp_path / "library")
    b = Book(path)
    src = put(
        c, t.source, org=org, origin="books", source_key="test", digest=b.fingerprint()
    )
    m = put(c, t.model, org=org, name="sample", version="demo", purpose="test")
    doc = import_book(c, store, org, src, b, set(), m)
    reading = c.execute(select(t.reading).where(t.reading.c.document == doc)).one()
    assert reading.text == "أصل" and reading.confidence is None
    assert c.scalar(select(t.revision.c.body).where(t.revision.c.document == doc))[
        "lines"
    ] == ["تصحيح"]
    assert not library(c, a)
