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
from .storage import Store, lock, digest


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
            meta, first, current, scores = book.resolve(n)
            if first is None:
                # Preserve the slot. Untrusted text, corrections and score files
                # remain in the source archive with the decision for this slot.
                put(c, t.page, **base, number=n, image=None, thumbnail=None)
                continue
            image, thumb = raster(book, pdf, first, meta["index"] + 1)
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


def audit_pages(c, book, document):
    """Compare each legacy slot independently, including the physical PDF page."""
    doc = c.execute(sa.select(t.document).where(t.document.c.id == document)).one()
    files = {
        r.id: r.digest
        for r in c.execute(sa.select(t.artifact).where(t.artifact.c.org == doc.org))
    }
    if files[doc.original] != digest(book.original.read_bytes()):
        raise ValueError("changed original")
    pages = {
        r.number: r
        for r in c.execute(sa.select(t.page).where(t.page.c.document == document))
    }
    if sorted(pages) != list(range(1, book.count + 1)):
        raise ValueError("changed page set")
    report = []
    pdf = (
        pdfium.PdfDocument(str(book.original))
        if book.original.suffix.lower() == ".pdf"
        else None
    )
    try:
        for n, page in pages.items():
            meta, first, current, scores = book.resolve(n)
            rows = c.execute(
                sa.text("""SELECT l.anchor,l.bounds,l.position,f.text,f.confidence
            FROM region r JOIN line l ON l.region=r.id LEFT JOIN first_reading f ON f.line=l.id
            WHERE r.page=:page ORDER BY r.position,l.position"""),
                {"page": page.id},
            ).all()
            revision = c.scalar(
                sa.select(t.revision.c.body).where(
                    t.revision.c.page == page.id, t.revision.c.token == f"current-{n}"
                )
            )
            actual = [
                files.get(page.image),
                files.get(page.thumbnail),
                [list(r) for r in rows],
                revision,
            ]
            expected = [None, None, [], None]
            if first is not None:
                image, thumb = raster(book, pdf, first, meta["index"] + 1)
                conf = {(tuple(i["box"]), i["text"]): i.get("score") for i in scores}
                values = []
                for pos, idx in enumerate(first["order"]):
                    line = first["lines"][idx]
                    values.append(
                        [
                            f"{n}-{idx}",
                            line["box"],
                            pos,
                            line["text"],
                            conf.get((tuple(line["box"]), line["text"])),
                        ]
                    )
                expected = [
                    digest(image),
                    digest(thumb),
                    values,
                    {
                        "lines": [x["text"] for x in current["lines"]],
                        "order": current["order"],
                    }
                    if current
                    else None,
                ]
            report.append(
                {
                    **meta,
                    "page": page.id,
                    "lines": len(rows),
                    "measured": sum(r.confidence is not None for r in rows),
                    "expected": code(expected),
                    "actual": code(actual),
                    "differences": [
                        k
                        for k, x, y in zip(
                            ("image", "thumbnail", "lines", "revision"),
                            expected,
                            actual,
                        )
                        if x != y
                    ],
                }
            )
    finally:
        if pdf:
            pdf.close()
    return sorted(report, key=lambda x: x["slot"])


def resolve_request(c, org, row):
    if "book_key" not in row:
        return None
    return c.execute(
        sa.select(t.document.c.id)
        .join(t.source, t.document.c.source == t.source.c.id)
        .where(
            t.source.c.org == org,
            t.source.c.origin == "books",
            t.source.c.source_key == row["book_key"],
        )
    ).scalar_one()


def review_retained(c, org, row, mapping):
    if row["group"] == "books":
        return mapping.document
    live = row["group"] == "requests" and row["scope"] == "development"
    target = resolve_request(c, org, row) if live else None
    previous = {
        "classification": mapping.classification,
        "document": mapping.document,
        "reason": mapping.evidence["reason"],
    }
    changed = (mapping.classification, mapping.document) != (row["status"], target)
    if live:
        req = c.execute(
            sa.select(t.request).where(
                t.request.c.org == org, t.request.c.source == mapping.source
            )
        ).one()
        if (req.status, req.document) != (row["status"], target):
            changed = True
            previous.update(
                request=req.id, request_document=req.document, request_status=req.status
            )
            c.execute(
                t.request.update()
                .where(t.request.c.id == req.id)
                .values(document=target, status=row["status"])
            )
    if changed:
        evidence = {
            **mapping.evidence,
            "history": [*mapping.evidence.get("history", []), previous],
            "reason": row["reason"],
            "decision": decision(row),
        }
        c.execute(
            t.match.update()
            .where(t.match.c.id == mapping.id)
            .values(classification=row["status"], document=target, evidence=evidence)
        )
    return target


def decision(row):
    return {
        k: row[k]
        for k in (
            "scope",
            "db",
            "content",
            "similar_source",
            "link",
            "relation",
            "book_key",
        )
        if k in row
    }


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
                if verified != set(mapping.evidence["artifacts"]) or (
                    key in books and mapping.classification != row["status"]
                ):
                    raise ValueError("existing mapping needs reconciliation")
                if key in books and mapping.document:
                    book = books[key]
                    if book.fingerprint() != row["digest"]:
                        raise ValueError("book changed")
                    differences = [
                        r
                        for r in audit_pages(c, book, mapping.document)
                        if r["differences"]
                    ]
                    if differences:
                        # Never modify an immutable reading in place. Preserve all IDs
                        # and revisions, block access until an explicit rebuild.
                        evidence = {**mapping.evidence, "page_hold": differences}
                        if evidence != mapping.evidence:
                            c.execute(
                                t.match.update()
                                .where(t.match.c.id == mapping.id)
                                .values(evidence=evidence)
                            )
                        processed.append(
                            (key, source.id, mapping.document, "quarantined")
                        )
                        continue
                target = review_retained(c, org, row, mapping)
                processed.append((key, source.id, target, "retained"))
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
                    target = resolve_request(c, org, row)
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
                    "decision": decision(row),
                    **(
                        {"slots": row["slots"], "unresolved": row["unresolved"]}
                        if key in books
                        else {}
                    ),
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
            {
                "processed": len(result),
                "new": sum(x[-1] == "inserted" for x in result),
                "quarantined": sum(x[-1] == "quarantined" for x in result),
            }
        )
    )
