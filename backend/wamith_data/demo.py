"""Local synthetic library for the schema, storage and recovery laboratory."""

from sqlalchemy import select

from . import schema as t
from .database import engine
from .library import library, put
from .recovery import results, resume
from .registry import choose, register
from .storage import Store, digest


def seed(c, store):
    if c.scalar(select(t.organization.c.id).limit(1)):
        raise ValueError("only initialize a new demo database")
    org = put(c, t.organization, name="Wamith sample")
    for i, role in enumerate(["reader", "premium", "admin"]):
        put(
            c,
            t.account,
            org=org,
            id="demo-" + str(i),
            role=role,
            label="Sample " + str(i),
        )
    model = register(
        c,
        store,
        org,
        b"synthetic",
        name="demonstration",
        version="local",
        usage="reader",
        format="sample",
        resource="cpu",
        source_key="sample",
        location_digest=digest(b"sample"),
    )
    choose(c, org, model)
    doc = store.upload(c, "demo-0", "كتاب تجريبي", "مستند محلي".encode())
    job = put(
        c,
        t.job,
        org=org,
        document=doc,
        id="demo-job",
        state="paused",
        token="demo",
        model=model,
    )
    for n in [1, 2, 3]:
        p = put(c, t.page, org=org, document=doc, number=n)
        put(c, t.unit, org=org, document=doc, job=job, page=p, state="pending")
        if n == 1:
            put(
                c,
                t.revision,
                org=org,
                document=doc,
                author="demo-0",
                page=p,
                body={"text": "تصحيح محفوظ"},
                provenance="demo",
                token="first",
            )
    resume(c, store, "demo-0", job, process, 1)


def process(n, model):
    return f"نتيجة الصفحة {n} · عينة محلية".encode()


def run(action, actor):
    store = Store()
    with engine().begin() as c:
        if action == "init":
            seed(c, store)
        if action == "resume":
            print("صفحات مستأنفة", resume(c, store, actor, "demo-job", process))
        docs = library(c, actor)
        print("عدد المستندات", len(docs))
        for row in docs:
            print(row.title)
            if action == "show":
                print(store.open_original(c, actor, row.id).decode())
                for n, data in results(c, store, actor, "demo-job").items():
                    print(n, data.decode())
                for body in c.scalars(
                    select(t.revision.c.body).where(t.revision.c.document == row.id)
                ):
                    print(body["text"])


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["init", "list", "show", "resume"])
    parser.add_argument(
        "--actor", choices=["demo-0", "demo-1", "demo-2"], default="demo-0"
    )
    args = parser.parse_args()
    run(args.action, args.actor)
