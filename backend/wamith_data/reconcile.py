"""Compare business rows and bytes independently from run logs."""

from hashlib import sha256

from sqlalchemy import inspect, select, text

from . import schema as t
from .database import engine
from .legacy import code, encode
from .storage import Store


def snapshot(c, store):
    tables = {}
    allowed = set(t.metadata.tables) | {"weight_binding", "model_default"}
    found = set(inspect(c).get_table_names(schema="public")) - {"alembic_version"}
    # Preserve R03 snapshot semantics when validating a populated upgrade.
    revision = c.scalar(text("SELECT version_num FROM alembic_version"))
    extensions = {
        "005": {
            "installation",
            "membership",
            "access_event",
            "web_session",
            "oidc_flow",
            "connector_preview",
        },
        "006": {"identity_review", "org_branch"},
        "013": {"queue_policy", "task_notice"},
        "012": {"processor"},
        "011": {"task", "task_unit", "task_attempt", "task_event"},
        "007": {"model_grant", "local_delegation"},
    }
    expected = allowed.copy()
    for version, names in extensions.items():
        if revision >= version:
            expected.update(names)
    if found != expected:
        raise ValueError("unexpected tables")
    for name in sorted(allowed):
        h = sha256()
        count = 0
        # An unknown historical timestamp must retain the original R03 digest.
        expr = "to_jsonb(r)"
        if name == "revision" and revision >= "010":
            expr = "CASE WHEN saved_at IS NULL THEN to_jsonb(r)-'saved_at' ELSE to_jsonb(r) END"
        for row in c.execute(
            text(
                "SELECT ("
                + expr
                + ')::text AS body FROM "'
                + name
                + '" AS r ORDER BY 1'
            )
        ):
            h.update(row.body.encode() + b"\n")
            count += 1
        tables[name] = dict(count=count, sha256=h.hexdigest())
    active = {}
    for row in c.execute(select(t.artifact)):
        store.read(row)
        active[row.id] = row.digest
    for row in c.execute(select(t.match)):
        if not set(row.evidence["artifacts"]) <= active.keys():
            raise ValueError("artifact missing")
        if not set(row.evidence["archive"].values()) <= active.keys():
            raise ValueError("archive missing")
    for stmt in [
        """SELECT count(*) FROM api_request a LEFT JOIN reconciliation m ON m.source=a.source
        JOIN import_source s ON s.id=a.source WHERE m.id IS NULL OR a.status<>m.classification
        OR s.origin<>'requests' OR a.document IS DISTINCT FROM m.document OR (a.status='matched')<>(a.document IS NOT NULL)""",
        "SELECT count(*) FROM document WHERE owner IS NULL AND source IS NULL",
        "SELECT count(*) FROM import_source s LEFT JOIN reconciliation r ON r.source=s.id WHERE r.id IS NULL",
        """SELECT count(*) FROM api_request a LEFT JOIN reconciliation m ON m.source=a.source
        JOIN import_source s ON s.id=a.source WHERE m.id IS NULL OR a.status<>m.classification
        OR s.origin<>'requests' OR a.document IS DISTINCT FROM m.document OR (a.status='matched')<>(a.document IS NOT NULL)""",
        "SELECT count(*) FROM document d JOIN artifact a ON d.original=a.id WHERE d.owner IS DISTINCT FROM a.owner",
        "SELECT count(*) FROM artifact WHERE object_key LIKE '%:%' OR object_key LIKE '/%'",
        "SELECT count(*) FROM reconciliation WHERE classification IN ('missing','test','duplicate') AND document IS NOT NULL",
    ]:
        if c.scalar(text(stmt)):
            raise ValueError("unreconciled scope")
    files = {}
    for f in sorted(store.root.rglob("*")):
        if f.is_symlink():
            raise ValueError("symlink")
        if f.is_file() and f.name != ".storage":
            files[f.relative_to(store.root).as_posix()] = sha256(
                f.read_bytes()
            ).hexdigest()
    tracked = {a.object_key for a in c.execute(select(t.artifact))}
    if tracked != files.keys():
        raise ValueError("orphan files")
    return dict(
        tables=tables,
        records=code(tables),
        objects=code(files),
        count=len(files),
        references=code(active),
        unexplained=0,
    )


if __name__ == "__main__":
    with engine().begin() as c:
        print(encode(snapshot(c, Store())).decode())
