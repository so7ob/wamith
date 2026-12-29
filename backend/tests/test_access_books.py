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
