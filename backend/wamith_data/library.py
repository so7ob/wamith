"""All library entrypoints take an internal account ID from the trusted caller."""

from sqlalchemy import select, text

from . import schema as t


def put(c, table, **values):
    return c.scalar(table.insert().values(**values).returning(table.c.id))


def principal(c, actor):
    if c.scalar(text("SELECT to_regclass('membership') IS NOT NULL")):
        if c.scalar(
            text(
                "SELECT NOT (enabled AND active) FROM membership WHERE account=:a"
            ).bindparams(a=actor)
        ):
            raise PermissionError()
    return c.execute(select(t.account).where(t.account.c.id == actor)).mappings().one()


def bind(c, actor, provider, issuer, subject, evidence):
    user = principal(c, actor)
    if not issuer.strip() or not subject.strip() or not evidence.strip():
        raise ValueError("directory proof required")
    return put(
        c,
        t.identity,
        account=actor,
        org=user.org,
        provider=provider,
        issuer=issuer,
        subject=subject,
        evidence=evidence,
    )


def available():
    return (
        ~select(t.match.c.id)
        .where(
            t.match.c.source == t.document.c.source,
            t.match.c.evidence.has_key("page_hold"),
        )
        .exists()
    )


def library(c, actor):
    user = principal(c, actor)
    d = t.document.c
    return list(
        c.execute(
            select(d.id, d.title)
            .where(d.org == user.org, d.owner == actor, ~d.deleted, available())
            .order_by(d.id)
        ).mappings()
    )


def access(c, actor, key, *, edit=False, reason="", include_deleted=False):
    user = principal(c, actor)
    d = t.document.c
    doc = (
        c.execute(select(t.document).where(d.org == user.org, d.id == key, available()))
        .mappings()
        .one_or_none()
    )
    if not doc or (doc.deleted and not include_deleted):
        raise PermissionError()
    if doc.owner != actor:
        if user.role != "admin" or edit or not reason.strip():
            raise PermissionError()
        put(
            c,
            t.audit,
            org=user.org,
            actor=actor,
            document=key,
            action="inspect",
            reason=reason,
        )
    return doc


def trash(c, actor, key, deleted=True):
    doc = access(c, actor, key, edit=True, include_deleted=True)
    c.execute(t.document.update().where(t.document.c.id == key).values(deleted=deleted))
    put(
        c,
        t.audit,
        org=doc.org,
        actor=actor,
        document=key,
        action="trash" if deleted else "restore",
        reason="owner",
    )
