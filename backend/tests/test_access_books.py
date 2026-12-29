from types import SimpleNamespace as Row
import pytest
from wamith_access.books import Library
from wamith_access.core import query
from wamith_data.library import put
from wamith_data import schema as t


def personal(c, users):
    org, a, b, admin = users
    query(c, "INSERT INTO installation(org,provider) VALUES(:o,'LDAP')", o=org)

    def seed(owner):
        file = put(
            c,
            t.artifact,
            org=org,
            owner=owner,
            bucket="originals",
            object_key="sample/" + owner,
            digest="0" * 64,
            size=0,
        )
        d = put(c, t.document, org=org, owner=owner, original=file, title="Book")
        return d, put(c, t.page, org=org, document=d, number=1)

    return (
        [
            Library(c, Row(org=org, id=k, role=r), "trace")
            for k, r in [(a, "reader"), (b, "premium"), (admin, "admin")]
        ],
        seed(a),
        seed(b),
    )


def test_page_version(c, users):
    (a, b, admin), (d, page), (other, foreign) = personal(c, users)
    assert a.search("book")["total"] == 1 and admin.search()["total"] == 0
    body = {"text": "نَصّ"}
    v = a.save(d, page, body, "operation")
    assert v == a.save(d, page, body, "operation")
    with pytest.raises(ValueError):
        a.save(d, page, {"text": "two"}, "operation")
    assert a.page(d, page)["versions"][0].body == body
    assert b.compare(other, foreign)["versions"] == []
    for action in [
        lambda: b.details(d),
        lambda: admin.details(d),
        lambda: a.page(d, foreign),
        lambda: a.compare(d, page),
        lambda: b.save(other, foreign, body, "x", v),
        lambda: admin.save(d, page, body, "y"),
    ]:
        with pytest.raises(PermissionError):
            action()


def test_inspection_and_bulk(c, users):
    from sqlalchemy.exc import DBAPIError

    (a, b, admin), (doc, page), (foreign, other) = personal(c, users)
    with pytest.raises(PermissionError):
        a.search(reason="support")
    assert admin.search(reason="support")["total"] == 2
    assert admin.page(doc, page, "quality")["page"] == page
    with pytest.raises(PermissionError):
        a.trash([doc, foreign], True)
    assert a.search()["total"] == 1
    assert a.trash([doc, doc], True) == {"updated": 1}
    assert not a.search()["items"] and a.search(deleted=True)["total"] == 1
    with pytest.raises(PermissionError):
        a.details(doc)
    with pytest.raises(PermissionError):
        b.trash([doc], False)
    a.trash([doc], False)
    assert admin.audit_trail()
    with pytest.raises(DBAPIError), c.begin_nested():
        query(c, "DELETE FROM access_event WHERE org=:o", o=users[0])
    assert admin.audit_trail()


def test_audited_results_follow_document_owner(c, users, tmp_path):
    from wamith_data.recovery import results
    from wamith_data.storage import initialize

    (a, b, admin), (doc, page), _ = personal(c, users)
    org = users[0]
    store = initialize(tmp_path / "data")
    model = put(c, t.model, org=org, name="reader", version="1", purpose="reader")
    job = put(
        c, t.job, org=org, document=doc, model=model, token="unit", state="complete"
    )
    r = store.save(c, org, a.user.id, "results", b"sample")
    put(
        c, t.unit, org=org, document=doc, job=job, page=page, state="complete", result=r
    )
    for u in [b, admin]:
        with pytest.raises(PermissionError):
            results(c, store, u.user.id, job)
    assert (
        results(c, store, admin.user.id, job, "support")
        == results(c, store, a.user.id, job)
        == {1: b"sample"}
    )
    assert (
        query(c, "SELECT action FROM audit WHERE document=:k", k=doc).one().action
        == "inspect"
    )


def test_audit_failure_denies_delivery(c, users, monkeypatch):
    (a, *_), (doc, page), _ = personal(c, users)

    def failed(*args, **kwargs):
        raise RuntimeError("unavailable")

    monkeypatch.setattr("wamith_access.books.event", failed)
    with pytest.raises(RuntimeError):
        a.page(doc, page)


def test_inactive_fixture_retains_history_without_acting(c, users, tmp_path):
    from wamith_access.samples import books, models
    from wamith_data.storage import initialize
    from wamith_data.library import library
    from wamith_data.recovery import results

    org, a, _, admin = users
    store = initialize(tmp_path / "fixtures")
    query(
        c,
        "INSERT INTO membership(org,account,employee,login,email,active) VALUES(:o,:a,'1','A','a@example.test',false)",
        o=org,
        a=a,
    )
    model = models(c, store, org)[0]
    books(c, store, org, model)
    books(c, store, org, model)
    with pytest.raises(PermissionError):
        library(c, a)
    job = query(c, "SELECT id FROM job WHERE org=:o", o=org).one().id
    with pytest.raises(PermissionError):
        results(c, store, a, job)
    assert results(c, store, admin, job, "support") == {1: "نتيجة 1".encode()}
    assert not query(c, "SELECT id FROM attempt WHERE org=:o", o=org).all()


def test_historical_audit_scope_and_export(c, users):
    from wamith_access.core import event

    (a, _, admin), _, _ = personal(c, users)
    marker = t.uid()
    event(c, a.user.id, "version.add", "omit-ref", marker, reason="omit-purpose")
    query(
        c,
        """INSERT INTO access_event(org,action,reference,result,reason,trace)
        SELECT org,'test','none','ok','',n::text FROM installation
        CROSS JOIN generate_series(1,305) n""",
    )
    recent = admin.audit_trail()
    assert len(recent) == 300 and marker not in str(recent)
    assert any(row.trace == marker for row in admin.audit_trail(before=recent[-1].id))
    matches = admin.audit_trail(marker)
    assert len(matches) == 1 and matches[0].action == "version.add"
    assert not admin.audit_trail("%_")
    redacted = admin.audit_export(marker)
    assert marker in str(redacted) and "omit-" not in str(redacted)
    with pytest.raises(PermissionError):
        a.audit_export(marker)
