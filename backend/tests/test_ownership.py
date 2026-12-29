import pytest
import sqlalchemy as s

from wamith_data import schema as t
from wamith_data.database import engine
from wamith_data.library import access, bind, library, put, trash


def make(c, org, owner):
    original = put(
        c,
        t.artifact,
        org=org,
        owner=owner,
        bucket="original",
        object_key="sample/" + t.uid(),
        digest="0" * 64,
        size=1,
    )
    return put(c, t.document, org=org, owner=owner, title="عينة", original=original)


def test_accounts(c, users):
    org, a, b, admin = users
    first = make(c, org, a)
    second = make(c, org, b)
    unknown = make(c, org, None)
    assert [d.id for d in library(c, a)] == [first]
    assert [d.id for d in library(c, b)] == [second]
    assert not library(c, admin)
    for key in [first, unknown]:
        for who in [b, admin]:
            with pytest.raises(PermissionError):
                access(c, who, key)
            with pytest.raises(PermissionError):
                access(c, who, key, edit=True, reason="support")
        assert access(c, admin, key, reason="support").id == key
    assert (
        c.scalar(
            s.select(s.func.count())
            .select_from(t.audit)
            .where(t.audit.c.actor == admin)
        )
        == 2
    )
    trash(c, a, first)
    assert not library(c, a)
    trash(c, a, first, False)
    assert access(c, a, first, edit=True).owner == a


def test_directory(c, users):
    _, a, b, _ = users
    for provider in ["LDAP", "Keycloak"]:
        bind(c, a, provider, provider, "subject", "verified link")
        with pytest.raises(s.exc.IntegrityError), c.begin_nested():
            bind(c, b, provider, provider, "subject", "same name")
    with pytest.raises(ValueError):
        bind(c, b, "LDAP", "lab", "other", " ")


def test_constraints(c, users):
    org, a, b, _ = users
    first = make(c, org, a)
    with pytest.raises(s.exc.DBAPIError), c.begin_nested():
        c.execute(t.document.update().where(t.document.c.id == first).values(owner=b))
    with pytest.raises(s.exc.IntegrityError), c.begin_nested():
        put(c, t.page, org=org, document="missing", number=1)
    other = put(c, t.organization, name="other")
    with pytest.raises(s.exc.IntegrityError), c.begin_nested():
        put(c, t.page, org=other, document=first, number=1)
    p = put(c, t.page, org=org, document=first, number=1)
    with pytest.raises(s.exc.IntegrityError), c.begin_nested():
        put(
            c,
            t.region,
            org=org,
            document=make(c, org, b),
            page=p,
            position=1,
            kind="body",
            bounds=[0, 0, 8, 8],
        )
    r = put(
        c,
        t.region,
        org=org,
        document=first,
        page=p,
        position=1,
        kind="body",
        bounds=[0, 0, 8, 8],
    )
    line = put(
        c,
        t.line,
        org=org,
        document=first,
        region=r,
        position=1,
        anchor="stable",
        bounds=[0, 1, 8, 2],
    )
    m = put(c, t.model, org=org, name="reader", version="sample", purpose="read")
    read = put(
        c,
        t.reading,
        org=org,
        document=first,
        line=line,
        text="أ",
        model=m,
        confidence=0.99,
    )
    with pytest.raises(s.exc.DBAPIError), c.begin_nested():
        c.execute(t.reading.update().where(t.reading.c.id == read).values(text="ب"))


def test_no_ambient_database(monkeypatch):
    monkeypatch.delenv("WAMITH_LAB")
    with pytest.raises(KeyError):
        engine()
