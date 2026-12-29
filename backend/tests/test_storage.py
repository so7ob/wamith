from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import pytest
from sqlalchemy import func, select, text

from wamith_data import schema as t
from wamith_data.library import library, put
from wamith_data.storage import Store, initialize


def test_upload_and_relocate(c, users, tmp_path):
    org, a, b, _ = users
    s = initialize(tmp_path / "objects")
    first = s.upload(c, a, "رحلة.pdf", b"abc")
    other = s.upload(c, a, "رحلة.pdf", b"abd")
    assert first != other
    assert s.upload(c, a, "another.pdf", b"abc") == first
    second = s.upload(c, b, "رحلة.pdf", b"abc")
    assert first != second
    with pytest.raises(PermissionError):
        s.open_original(c, b, first)
    assert len(library(c, b)) == 1
    copy = Store(s.root.rename(tmp_path / "objects-2"))
    assert not s.root.exists()
    assert copy.open_original(c, a, first) == b"abc"
    assert copy.open_original(c, a, other) == b"abd"
    row = c.execute(
        select(t.artifact)
        .join(t.document, t.document.c.original == t.artifact.c.id)
        .where(t.document.c.id == first)
    ).one()
    path = copy.path(row.object_key)
    path.unlink()
    with pytest.raises(FileNotFoundError):
        copy.open_original(c, a, first)
    assert copy.upload(c, a, "repaired", b"abc") == first
    path.write_bytes(b"bad")
    with pytest.raises(OSError):
        copy.open_original(c, a, first)
    with pytest.raises(ValueError):
        copy.path("../objects-20/results/other")
    with pytest.raises(ValueError):
        copy.path("/outside/storage/key")
    (copy.root / "exports" / "redirect").symlink_to(tmp_path)
    with pytest.raises(ValueError):
        copy.path("exports/redirect/a")


def test_interrupted_write(c, users, tmp_path):
    org, a, _, _ = users
    store = initialize(tmp_path / "objects")
    with (
        patch("os.link", side_effect=InterruptedError()),
        pytest.raises(InterruptedError),
    ):
        store.upload(c, a, "temp", b"content")
    assert not library(c, a)
    assert not c.scalar(
        select(func.count()).select_from(t.artifact).where(t.artifact.c.org == org)
    )
    assert store.upload(c, a, "temp", b"content")


def test_concurrency(db, tmp_path):
    name = "test_" + t.uid().replace("-", "")
    store = initialize(tmp_path / "objects")
    # Use a separate schema for concurrent transactions that must commit.
    with db.begin() as c:
        c.execute(text("CREATE SCHEMA " + name))
        c.execute(text("SET LOCAL search_path TO " + name))
        t.metadata.create_all(c, checkfirst=False)
        org = put(c, t.organization, name="test")
        user = put(c, t.account, org=org, label="test", role="reader")

    def upload(i):
        with db.begin() as c:
            c.execute(text("SET LOCAL search_path TO " + name))
            return store.upload(c, user, str(i), b"same")

    try:
        with ThreadPoolExecutor(4) as pool:
            assert len(set(pool.map(upload, range(10)))) == 1
    finally:
        with db.begin() as c:
            c.execute(text("DROP SCHEMA " + name + " CASCADE"))
