"""Content-verified files. Never resolve a supplied title as a filename."""

import os
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile

from sqlalchemy import select, text

from . import schema as t
from .database import lab
from .library import access, principal, put

BUCKETS = (
    "originals",
    "pages",
    "thumbnails",
    "results",
    "revisions",
    "exports",
    "models",
    "datasets",
    "logs",
    "backups",
    "quarantine",
)


def check_root(path):
    base = lab()
    p = Path(path)
    if (
        not p.is_absolute()
        or p.resolve() != p
        or p.is_relative_to(base)
        or p.is_relative_to(Path(__file__).resolve().parents[2])
    ):
        raise ValueError("separate absolute root required")
    return p, (base / ".wamith-lab").read_bytes()


def initialize(path):
    root, marker = check_root(path)
    root.mkdir(mode=0o700)
    (root / ".storage").write_bytes(marker)
    for bucket in BUCKETS:
        (root / bucket).mkdir(mode=0o700)
    return Store(root)


def digest(data):
    return sha256(data).hexdigest()


def lock(c, key):
    c.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"), {"key": key}
    )


class Store:
    def __init__(self, path=None):
        self.root, marker = check_root(path or os.environ["WAMITH_STORAGE"])
        if (
            self.root.stat().st_mode & 0o077
            or (self.root / ".storage").read_bytes() != marker
        ):
            raise ValueError("wrong storage identity")

    def path(self, key):
        p = self.root / key
        if (
            not p.is_relative_to(self.root)
            or p.resolve() != p
            or len(p.relative_to(self.root).parts) != 3
            or p.relative_to(self.root).parts[0] not in BUCKETS
        ):
            raise ValueError("invalid object key")
        return p

    def read(self, row):
        data = self.path(row.object_key).read_bytes()
        if digest(data) != row.digest or len(data) != row.size:
            raise OSError("artifact differs")
        return data

    def save(self, c, org, owner, bucket, content):
        if bucket not in BUCKETS:
            raise ValueError("bucket")
        h = digest(content)
        scope = digest((org + "\0" + (owner or "")).encode())
        key = f"{bucket}/{scope}/{h}"
        lock(c, key)
        dest = self.path(key)
        dest.parent.mkdir(exist_ok=True, mode=0o700)
        if not dest.exists():
            with NamedTemporaryFile(dir=dest.parent) as f:
                f.write(content)
                f.flush()
                os.fsync(f.fileno())
                os.link(f.name, dest)
            fd = os.open(dest.parent, os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        if digest(dest.read_bytes()) != h:
            raise OSError("stored content mismatch")
        a = t.artifact.c
        existing = c.scalar(select(a.id).where(a.org == org, a.object_key == key))
        if existing:
            return existing
        return put(
            c,
            t.artifact,
            org=org,
            owner=owner,
            bucket=bucket,
            object_key=key,
            digest=h,
            size=len(content),
        )

    def upload(self, c, actor, title, content):
        org = principal(c, actor).org
        original = self.save(c, org, actor, "originals", content)
        d = t.document.c
        found = c.scalar(
            select(d.id).where(
                d.owner == actor, d.original == original, d.source.is_(None), ~d.deleted
            )
        )
        if found:
            return found
        return put(c, t.document, org=org, owner=actor, original=original, title=title)

    def open_original(self, c, actor, doc, reason=""):
        row = access(c, actor, doc, reason=reason)
        item = c.execute(
            select(t.artifact).where(t.artifact.c.id == row.original)
        ).one()
        if item.org != row.org or item.owner != row.owner or item.bucket != "originals":
            raise PermissionError()
        return self.read(item)


if __name__ == "__main__":
    print(initialize(os.environ["WAMITH_STORAGE"]).root.name)
