"""Explicit, resumable application of a reviewed dry-run fingerprint."""

import json
from contextlib import closing
from io import BytesIO
from pathlib import Path

import pypdfium2 as pdfium
import sqlalchemy as sa
from PIL import Image

from . import schema as t
from .database import engine, lab
from .legacy import Book, code, database_rows, databases, encode, scan
from .library import put
from .storage import Store, lock


def raster(book, pdf, page, index):
    if pdf is None:
        with Image.open(book.original) as file:
            image = file.convert("RGB")
    else:
        source = page.get("source") or {}
        with closing(pdf[source.get("index", index - 1)]) as sheet:
            bitmap = sheet.render(scale=1.0)
            image = bitmap.to_pil().convert("RGB")
            bitmap.close()
    for width in [1440, 240]:
        image.thumbnail((width, width * 2))
        buf = BytesIO()
        image.save(buf, format="PNG")
        yield buf.getvalue()


def import_book(c, store, org, source, book, assets, model):
    def save(group, data):
        key = store.save(c, org, None, group, data)
        assets.add(key)
        return key

    original = save("originals", book.original.read_bytes())
    doc = put(
        c,
        t.document,
        org=org,
        owner=None,
        title=book.info["title"],
        source=source,
        original=original,
    )
    base = dict(document=doc, org=org)
    pdf = (
        pdfium.PdfDocument(str(book.original))
        if book.original.suffix.lower() == ".pdf"
        else None
    )
    try:
        for n in range(1, book.count + 1):
            first, current, scores = book.page(n)
            if not first:
                raise ValueError("first reading absent")
            image, thumb = raster(book, pdf, first, n)
            page = put(
                c,
                t.page,
                **base,
                number=n,
                image=save("pages", image),
                thumbnail=save("thumbnails", thumb),
            )
            region = put(
                c,
                t.region,
                **base,
                page=page,
                position=0,
                bounds=[0, 0, first["width"], first["height"]],
                kind="page",
            )
            confidence = {(tuple(i["box"]), i["text"]): i.get("score") for i in scores}
            lines = []
            readings = []
            for position, idx in enumerate(first["order"]):
                line = first["lines"][idx]
                key = t.uid()
                lines.append(
                    dict(
                        **base,
                        id=key,
                        region=region,
                        anchor=f"{n}-{idx}",
                        bounds=line["box"],
                        position=position,
                    )
                )
                readings.append(
                    dict(
                        **base,
                        line=key,
                        model=model,
                        text=line["text"],
                        confidence=confidence.get((tuple(line["box"]), line["text"])),
                    )
                )
            if lines:
                c.execute(t.line.insert(), lines)
                c.execute(t.reading.insert(), readings)

            def body(data):
                return {
                    "lines": [x["text"] for x in data["lines"]],
                    "order": data["order"],
                }

            save("results", encode(body(first)))
            if current:
                content = body(current)
                revision = put(
                    c,
                    t.revision,
                    **base,
                    page=page,
                    body=content,
                    provenance="legacy-selected",
                    token=f"current-{n}",
                )
                save("revisions", encode(content))
                output = save(
                    "exports",
                    "\n".join(
                        content["lines"][idx] for idx in content["order"]
                    ).encode(),
                )
                put(
                    c,
                    t.export,
                    **base,
                    revision=revision,
                    format="TXT",
                    scope={"page": n},
                    file=output,
                )
    finally:
        if pdf:
            pdf.close()
    return doc


def apply(root, expected, org, *, interrupt_after=None):
    root = Path(root).resolve(strict=True)
    plan = scan(root)
    if not expected or expected != plan["fingerprint"]:
        raise ValueError("stale plan")
    store = Store()
    for other in [lab(), store.root]:
        if root.is_relative_to(other) or other.is_relative_to(root):
            raise ValueError("overlapping source")
    books = {
        code(["books", p.parent.name]): Book(p.parent)
        for p in (root / "books").glob("*/studio.json")
    }
    raw = {
        code([k, [path.relative_to(root).as_posix(), v["source_row"]]]): v
        for _, path in databases(root / "dbs")
        for k, v in database_rows(path)
    }
    db = engine()
    processed = []
    for row in plan["items"]:
        key = row["key"]
        with db.begin() as c:
            lock(c, org + "-legacy")
            if not c.scalar(
                sa.select(t.organization.c.id).where(t.organization.c.id == org)
            ):
                raise ValueError("unknown organization")
            src = t.source.c
            source = c.execute(
                sa.select(t.source).where(
                    src.org == org, src.origin == row["group"], src.source_key == key
                )
            ).one_or_none()
            if source:
                if source.digest != row["digest"]:
                    raise ValueError("changed source needs review")
                mapping = c.execute(
                    sa.select(t.match).where(t.match.c.source == source.id)
                ).one()
                verified = set()
                for a in c.execute(
                    sa.select(t.artifact).where(
                        t.artifact.c.id.in_(mapping.evidence["artifacts"])
                    )
                ):
                    store.read(a)
                    verified.add(a.id)
                if (
                    verified != set(mapping.evidence["artifacts"])
                    or mapping.classification != row["status"]
                ):
                    raise ValueError("existing mapping needs reconciliation")
                processed.append((key, source.id, mapping.document, "retained"))
                continue
            source = put(
                c,
                t.source,
                org=org,
                origin=row["group"],
                source_key=key,
                digest=row["digest"],
            )
            files = set()
            target = None
            if key in books:
                b = books[key]
                if b.fingerprint() != row["digest"]:
                    raise ValueError("book changed")
                archive = {}
                for file in b.files():
                    data = file.read_bytes()
                    archive[code(file.relative_to(b.path).as_posix())] = store.save(
                        c, org, None, "quarantine", data
                    )
                files.update(archive.values())
                if row["status"] == "unknown_owner":
                    m = t.model.c
                    model = c.scalar(
                        sa.select(m.id).where(
                            m.org == org, m.purpose == "legacy", m.name == "unverified"
                        )
                    )
                    if not model:
                        model = put(
                            c,
                            t.model,
                            org=org,
                            name="unverified",
                            purpose="legacy",
                            version="unknown",
                        )
                    target = import_book(c, store, org, source, b, files, model)
            else:
                if code(raw[key]) != row["digest"]:
                    raise ValueError("record changed")
                archive = {}
                files.add(store.save(c, org, None, "quarantine", encode(raw[key])))
                if row["group"] == "requests" and row["scope"] == "development":
                    if "book_key" in row:
                        target = c.execute(
                            sa.select(t.document.c.id)
                            .join(t.source, t.document.c.source == src.id)
                            .where(
                                src.org == org,
                                src.origin == "books",
                                src.source_key == row["book_key"],
                            )
                        ).scalar_one()
                    put(
                        c,
                        t.request,
                        org=org,
                        source=source,
                        document=target,
                        status=row["status"],
                    )
            put(
                c,
                t.match,
                org=org,
                source=source,
                document=target,
                classification=row["status"],
                evidence={
                    "reason": row["reason"],
                    "archive": archive,
                    "artifacts": sorted(files),
                },
            )
            processed.append((key, source, target, "inserted"))
            if interrupt_after == len(processed):
                raise InterruptedError("injected before commit")
    return processed


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("directory")
    parser.add_argument("--apply", required=True, metavar="REVIEWED_SHA256")
    parser.add_argument("--organization", required=True)
    args = parser.parse_args()
    result = apply(args.directory, args.apply, args.organization)
    print(
        json.dumps(
            {"processed": len(result), "new": sum(x[-1] == "inserted" for x in result)}
        )
    )
