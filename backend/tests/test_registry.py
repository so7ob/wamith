import pytest
import sqlalchemy as sa

from wamith_data import registry as r
from wamith_data import schema as t
from wamith_data.library import put
from wamith_data.storage import digest, initialize


def test_versions_share_physical_content_without_scope_leak(c, users, tmp_path):
    org, a, _, _ = users
    store = initialize(tmp_path / "store")

    def register(name, usage, content=b"v1"):
        return r.register(
            c,
            store,
            org,
            content,
            name=name,
            usage=usage,
            version="1",
            format="sample",
            resource="cpu",
            source_key=name,
            location_digest=digest(name.encode()),
        )

    first = register("first", "reader")
    second = register("next", "reader", b"v2")
    test = register("fixture", "test")
    train = register("checkpoint", "training")
    assert register("first", "reader") == first
    with pytest.raises(ValueError):
        register("first", "reader", b"v3")
    assert len({first, second, test, train}) == 4
    assert (
        c.scalar(
            sa.select(sa.func.count())
            .select_from(t.artifact)
            .where(t.artifact.c.org == org)
        )
        == 2
    )
    doc = store.upload(c, a, "book", b"sample")
    r.choose(c, org, first)
    job = put(
        c, t.job, org=org, document=doc, state="paused", token="test", model=first
    )
    r.choose(c, org, second)
    assert r.resolve(c, store, org, "reader") == (second, b"v2")
    assert r.resolve(c, store, org, "reader", job=job) == (first, b"v1")
    for usage, key in [("test", test), ("training", train)]:
        with pytest.raises(sa.exc.IntegrityError), c.begin_nested():
            r.choose(c, org, key)
        with pytest.raises(LookupError):
            r.resolve(c, store, org, usage, job=job)
        r.choose(c, org, key, usage)
        assert r.resolve(c, store, org, usage) == (key, b"v1")


def test_inventory(tmp_path):
    for name in ["test.onnx", "copy.onnx", "train.safetensors"]:
        (tmp_path / name).write_bytes(b"test")
    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv" / "example.onnx").write_bytes(b"example")
    rows, excluded = r.inventory(tmp_path)
    assert len(rows) == 3 and len({x["sha256"] for x in rows}) == 1
    assert excluded == {".onnx": 1}
