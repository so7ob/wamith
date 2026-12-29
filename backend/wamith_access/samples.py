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
        models(c, store, org)


if __name__ == "__main__":
    seed()
