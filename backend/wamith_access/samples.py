"""Populate a connected test installation with synthetic model metadata."""

import os
from pathlib import Path
from wamith_data.database import engine
from wamith_data.storage import Store, initialize, digest
from wamith_data.registry import register, choose
from .core import setting


def models(c, store, org):
    ids = []
    for code, name in [
        ("standard", "قارئ العينة"),
        ("alternate", "قارئ المقارنة"),
        ("restricted", "قارئ محدود"),
    ]:
        data = ("synthetic-" + code).encode()
        ids.append(
            register(
                c,
                store,
                org,
                data,
                name=name,
                version="sample",
                usage="reader",
                format="sample",
                resource="cpu",
                source_key="example-" + code,
                location_digest=digest(data),
            )
        )
    choose(c, org, ids[0])
    return ids


def seed():
    path = Path(os.environ["WAMITH_STORAGE"])
    store = Store() if path.exists() else initialize(path)
    with engine().begin() as c:
        org = setting(c).org
        books(c, store, org, models(c, store, org)[0])


def books(c, store, org, model):
    from io import BytesIO
    from PIL import Image
    from wamith_data import schema as t
    from wamith_data.library import put
    from wamith_data.recovery import resume
    from .core import query

    users = query(
        c,
        "SELECT account,employee,enabled,active FROM membership WHERE org=:o ORDER BY employee",
        o=org,
    ).all()
    for index, u in enumerate([*users, None]):
        who = u.account if u else None
        code = u.employee if u else "unassigned"
        name = "دفتر الرحلات · " + code
        if query(
            c, "SELECT id FROM document WHERE org=:o AND title=:n", o=org, n=name
        ).first():
            continue
        raw = ("الأصل · " + code).encode()

        def save(bucket, data):
            return store.save(c, org, who, bucket, data)

        doc = put(
            c,
            t.document,
            org=org,
            owner=who,
            original=save("originals", raw),
            title=name,
        )

        def add(table, **params):
            return put(c, table, org=org, document=doc, **params)

        def raster(width):
            out = BytesIO()
            Image.new("RGB", (width, width + 5), (182, 218, 196 + index)).save(
                out, format="PNG"
            )
            return out.getvalue()

        p = add(
            t.page,
            number=1,
            image=save("pages", raster(250)),
            thumbnail=save("thumbnails", raster(50)),
        )
        reg = add(
            t.region, page=p, position=0, bounds=[0, 0, 210, 52], kind="paragraph"
        )
        line = add(
            t.line, region=reg, position=0, anchor="line-1", bounds=[2, 3, 151, 45]
        )
        add(
            t.reading,
            line=line,
            model=model,
            text="فِي مَرْفَإِ الْمَدِينَةِ · " + code,
            confidence=0.94,
        )
        rev = add(
            t.revision,
            page=p,
            author=who,
            body={"text": "عند المرفأ · " + code},
            provenance="sample",
            token="sample",
        )
        add(
            t.correction,
            line=line,
            revision=rev,
            start_word=0,
            end_word=1,
            replacement="عند",
            source="sample",
        )
        add(
            t.export,
            revision=rev,
            file=save("exports", ("مرفق " + code).encode()),
            format="txt",
            scope={"page": 1},
        )
        if who:
            add(t.draft, author=who, page=p, body={"text": "مسودة " + code})
            if not (u.enabled and u.active):
                # A historical result is fixture data. Never resume work as an inactive principal.
                job = add(t.job, model=model, token="job-" + code, state="complete")
                add(
                    t.unit,
                    page=p,
                    job=job,
                    state="complete",
                    result=save("results", ("نتيجة " + code).encode()),
                )
                continue
            job = add(t.job, model=model, token="job-" + code, state="pending")
            add(t.unit, page=p, job=job, state="pending")
            resume(c, store, who, job, lambda n, m: ("نتيجة " + code).encode())


if __name__ == "__main__":
    seed()
