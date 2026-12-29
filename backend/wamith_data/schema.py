"""Frozen R03.01 relational contract. Add new revisions separately."""

from uuid import uuid4

import sqlalchemy as s
from sqlalchemy.dialects.postgresql import JSONB

metadata = s.MetaData()


def uid():
    return str(uuid4())


def col(name, kind=s.Text, **kw):
    return s.Column(name, kind, nullable=kw.pop("nullable", False), **kw)


def unique(*names):
    return s.UniqueConstraint(*names)


def check(expr):
    return s.CheckConstraint(expr)


def table(name, *fields):
    return s.Table(name, metadata, col("id", primary_key=True, default=uid), *fields)


organization = table("organization", col("name"))


def ref(label, target, optional=False):
    return s.Column(
        label,
        s.Text,
        s.ForeignKey(target + ".id", ondelete="RESTRICT"),
        nullable=optional,
    )


def tenant(name, *fields):
    return table(name, ref("org", "organization"), unique("org", "id"), *fields)


def link(label, target, optional=False):
    return col(label, nullable=optional), s.ForeignKeyConstraint(
        ["org", label], [target + ".org", target + ".id"], ondelete="RESTRICT"
    )


account = tenant(
    "account", col("label"), col("role"), check("role IN ('reader','premium','admin')")
)
identity = tenant(
    "identity",
    *link("account", "account"),
    col("issuer"),
    col("subject"),
    col("provider"),
    col("evidence"),
    check(
        "provider IN ('LDAP','Keycloak') AND length(trim(evidence))>0 AND length(trim(subject))>0"
    ),
    unique("org", "issuer", "subject"),
)
source = tenant(
    "import_source",
    col("origin"),
    col("source_key"),
    col("digest"),
    unique("org", "origin", "source_key", "digest"),
)
artifact = tenant(
    "artifact",
    *link("owner", "account", True),
    col("bucket"),
    col("object_key"),
    col("digest"),
    col("size", s.BigInteger),
    check(
        "size>=0 AND digest ~ '^[a-f0-9]{64}$' AND object_key ~ '^[a-z0-9_-]+(/[a-z0-9_-]+)*$'"
    ),
    unique("org", "object_key"),
)
model = tenant(
    "model_version",
    col("name"),
    col("version"),
    col("purpose"),
    unique("org", "name", "version", "purpose"),
)
document = tenant(
    "document",
    *link("owner", "account", True),
    *link("original", "artifact"),
    *link("source", "import_source", True),
    col("title"),
    col("deleted", s.Boolean, default=False),
    unique("org", "source"),
)
audit = tenant(
    "audit",
    *link("actor", "account"),
    *link("document", "document"),
    col("action"),
    col("reason"),
    col("at", s.DateTime(timezone=True), server_default=s.func.now()),
)


def child(name, *fields):
    return tenant(
        name, *link("document", "document"), unique("document", "id"), *fields
    )


def within(label, target, optional=False):
    return col(label, nullable=optional), s.ForeignKeyConstraint(
        ["document", label], [target + ".document", target + ".id"], ondelete="RESTRICT"
    )


page = child(
    "page",
    col("number", s.Integer),
    check("number>0"),
    *link("image", "artifact", True),
    *link("thumbnail", "artifact", True),
    unique("document", "number"),
)
region = child(
    "region",
    *within("page", "page"),
    col("position", s.Integer),
    col("bounds", JSONB),
    col("kind"),
    unique("page", "position"),
    check(
        "position>=0 AND jsonb_typeof(bounds)='array' AND jsonb_array_length(bounds)=4"
    ),
)
line = child(
    "line",
    *within("region", "region"),
    col("position", s.Integer),
    col("anchor"),
    col("bounds", JSONB),
    unique("region", "position"),
    unique("document", "anchor"),
    check("position>=0"),
)
reading = child(
    "first_reading",
    *within("line", "line"),
    *link("model", "model_version"),
    col("text"),
    col("confidence", s.Float),
    check("confidence between 0 and 1"),
    unique("line"),
)
draft = child(
    "draft",
    *link("author", "account"),
    *within("page", "page"),
    col("body", JSONB),
    unique("page", "author"),
)
revision = child(
    "revision",
    *within("page", "page"),
    *link("author", "account", True),
    *within("parent", "revision", True),
    col("body", JSONB),
    col("provenance"),
    col("token"),
    unique("document", "token"),
    check("parent IS NULL OR id<>parent"),
)
correction = child(
    "correction",
    *within("revision", "revision"),
    *within("line", "line"),
    col("start_word", s.Integer),
    col("end_word", s.Integer),
    col("replacement"),
    col("source"),
    check("start_word>=0 AND end_word>start_word"),
    unique("revision", "line", "start_word", "end_word"),
)
export = child(
    "export",
    *within("revision", "revision", True),
    *link("file", "artifact"),
    col("format"),
    col("scope", JSONB),
)
job = child(
    "job",
    *link("model", "model_version"),
    col("state"),
    col("token"),
    unique("org", "token"),
    check("state IN ('pending','running','paused','failed','complete','cancelled')"),
)
attempt = child(
    "attempt",
    *within("job", "job"),
    col("ordinal", s.Integer),
    col("state"),
    unique("job", "ordinal"),
    check("ordinal>0"),
)
unit = child(
    "job_page",
    *within("job", "job"),
    *within("page", "page"),
    *link("result", "artifact", True),
    col("state"),
    unique("job", "page"),
    check(
        "state IN ('pending','running','failed','complete') AND (state!='complete' OR result IS NOT NULL)"
    ),
)
request = tenant(
    "api_request",
    *link("owner", "account", True),
    *link("document", "document", True),
    *link("source", "import_source"),
    col("status"),
    unique("org", "source"),
)
match = tenant(
    "reconciliation",
    *link("source", "import_source"),
    *link("document", "document", True),
    col("classification"),
    col("evidence", JSONB),
    unique("source"),
)
for t in metadata.tables.values():
    if "org" in t.c and "document" in t.c:
        s.Index("ix_" + t.name + "_document", t.c.org, t.c.document)
