import json
from io import BytesIO

import pytest
from PIL import Image
from sqlalchemy import select
from wamith_data import schema as t

from wamith_data.legacy import Book, scan
from wamith_data.library import put
from wamith_data.storage import Store, initialize
from wamith_data.transfer import apply


def sample(root, missing=(2,), indexed=False):
    base = root / "books/demo"
    base.mkdir(parents=True)
    info = {"title": "عينة", "count": 3, "source": "demo.pdf", "revision": "later"}
    (base / "studio.json").write_text(json.dumps(info))
    frames = [Image.new("RGB", (90, 120), color) for color in ["red", "green", "blue"]]
    frames[0].save(base / "demo.pdf", save_all=True, append_images=frames[1:])
    for folder in ["original/pages", "later/pages", "original.confidence"]:
        (base / folder).mkdir(parents=True)
    for n in range(1, 4):
        name = f"p{n:04d}.json"
        line = {"box": [n, n, 20, 20], "text": ["الأولى", "الثانية", "الثالثة"][n - 1]}
        page = {
            "width": 90,
            "height": 120,
            "source": {"index": n - 1},
            "order": [0],
            "lines": [line],
        }
        if n not in missing:
            (base / "original/pages" / name).write_text(json.dumps(page))
        (base / "original.confidence" / name).write_text(
            json.dumps([{**line, "score": n / 10}])
        )
        line["text"] += f" · {n}"
        (base / "later/pages" / name).write_text(json.dumps(page))
    if indexed:
        (base / "original/manifest.json").write_text(
            json.dumps({"pages": [{"id": f"p{n:04d}"} for n in range(1, 4)]})
        )
    return base


@pytest.mark.parametrize("indexed", [False, True])
@pytest.mark.parametrize("missing", [(2,), (1,), (3,), (1, 2)])
def test_gap_before_discovery(tmp_path, indexed, missing):
    b = Book(sample(tmp_path, missing, indexed))
    assert b.loaded == 0
    assert [b.page(i)[0] is None for i in range(1, 4)] == [
        n in missing for n in range(1, 4)
    ]
    assert scan(tmp_path)["summary"]["missing_json"] == len(missing)


def target(db, monkeypatch, tmp_path):
    monkeypatch.setenv("WAMITH_STORAGE", str(tmp_path / "assets"))
    initialize(tmp_path / "assets")
    with db.begin() as c:
        return put(c, t.organization, name="integration test")


@pytest.mark.parametrize("indexed", [False, True])
def test_page_reopen(tmp_path, monkeypatch, db, indexed):
    root = tmp_path / "input"
    sample(root, indexed=indexed)
    org = target(db, monkeypatch, tmp_path)
    plan = scan(root)
    with pytest.raises(InterruptedError):
        apply(root, plan["fingerprint"], org, interrupt_after=1)
    assert apply(root, plan["fingerprint"], org)[0][-1] == "inserted"
    (tmp_path / "assets").rename(tmp_path / "نقل")
    monkeypatch.setenv("WAMITH_STORAGE", str(tmp_path / "نقل"))
    assert apply(root, plan["fingerprint"], org)[0][-1] == "retained"
    with db.connect() as c:
        pages = c.execute(
            select(t.page).where(t.page.c.org == org).order_by(t.page.c.number)
        ).all()
        assert [p.number for p in pages] == [1, 2, 3]
        for p in pages:
            n = p.number
            rows = c.execute(
                select(t.line.c.bounds, t.reading.c.text, t.reading.c.confidence)
                .select_from(
                    t.region.join(t.line, t.line.c.region == t.region.c.id).join(
                        t.reading, t.reading.c.line == t.line.c.id
                    )
                )
                .where(t.region.c.page == p.id)
            ).all()
            versions = c.scalars(
                select(t.revision.c.body).where(t.revision.c.page == p.id)
            ).all()
            if n == 2:
                assert not rows and not versions and not p.image
                continue
            title = "الأولى" if n == 1 else "الثالثة"
            assert rows == [([n, n, 20, 20], title, n / 10)]
            assert versions == [{"lines": [title + f" · {n}"], "order": [0]}]
            a = c.execute(select(t.artifact).where(t.artifact.c.id == p.image)).one()
            rgb = Image.open(BytesIO(Store().read(a))).getpixel((30, 30))
            assert rgb[0 if n == 1 else 2] > 240


def test_partial_unordered_and_legacy(tmp_path):
    path = sample(tmp_path)
    manifest = path / "original/manifest.json"
    manifest.write_text(json.dumps({"pages": [{"id": "p0003"}, {"id": "p0001"}]}))
    assert Book(path).page(2)[0] is None
    assert Book(path).page(3)[0]["lines"][0]["text"] == "الثالثة"
    for folder in ["original/pages", "later/pages", "original.confidence"]:
        (path / folder / "p0003.json").rename(path / folder / "legacy.json")
    manifest.write_text(json.dumps({"pages": [{"id": "legacy", "position": 3}]}))
    assert Book(path).page(3)[0]["lines"][0]["text"] == "الثالثة"
    manifest.unlink()
    assert Book(path).page(3)[0] is None and Book(path).unknown


def test_conflicting_and_missing_revision(tmp_path):
    path = sample(tmp_path, ())
    (path / "later/pages/p0001.json").unlink()
    assert Book(path).resolve(1)[0]["state"] == "missing_revision"
    f = path / "original/pages/p0002.json"
    f.write_text(json.dumps({**json.loads(f.read_text()), "id": "p0003"}))
    assert Book(path).resolve(2)[0]["state"] == "conflict"
    manifest = path / "original/manifest.json"
    manifest.write_text(json.dumps({"pages": [{"id": "p0003", "position": 2}]}))
    assert Book(path).page(3)[0] is None


def test_retained_wrong_page_held_without_overwriting_history(
    tmp_path, monkeypatch, db
):
    from wamith_data.library import access

    root = tmp_path / "input"
    sample(root, ())
    org = target(db, monkeypatch, tmp_path)
    checksum = scan(root)["fingerprint"]
    _, src, doc, _ = apply(root, checksum, org)[0]
    with db.begin() as c:
        admin = put(c, t.account, org=org, label="Administrator", role="admin")
        image = c.scalar(
            select(t.page.c.image).where(t.page.c.document == doc, t.page.c.number == 3)
        )
        c.execute(
            t.page.update()
            .where(t.page.c.document == doc, t.page.c.number == 2)
            .values(image=image)
        )
    for _ in range(2):
        assert apply(root, checksum, org)[0][-1] == "quarantined"
        with db.connect() as c:
            evidence = c.scalar(
                select(t.match.c.evidence).where(t.match.c.source == src)
            )
            assert evidence["page_hold"][0]["slot"] == 2
            with pytest.raises(PermissionError):
                access(c, admin, doc, reason="review")
            assert (
                len(
                    c.scalars(
                        select(t.revision.c.id).where(t.revision.c.document == doc)
                    ).all()
                )
                == 3
            )
