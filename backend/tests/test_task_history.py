"""History is immutable. A model preference only controls new work."""

from uuid import uuid4

import pytest
from wamith_access.core import query
from wamith_access.tasks import Submit, checked, create, list_tasks
from wamith_access.dispatch import claim, stop
from wamith_data import registry, schema
from wamith_data.library import put
from wamith_data.storage import initialize, digest


def test_history_is_not_execution(c, users, tmp_path, monkeypatch):
    from wamith_access.tasks import READERS

    # Explicitly pin this test's synthetic reader, never a production resource.
    for alias in ("v1", "baseline"):
        monkeypatch.setitem(READERS, alias, digest(b"example"))
    org, owner, peer, _ = users
    store = initialize(tmp_path / "store")
    query(
        c,
        "INSERT INTO membership(org,account,employee,login,email,active) VALUES(:o,:u,'A','local','',true)",
        o=org,
        u=owner,
    )
    user, other = [
        query(c, "select * from account where id=:a", a=uid).one()
        for uid in (owner, peer)
    ]
    doc = store.upload(c, owner, "Sample", b"sample")
    image = store.save(c, org, owner, "pages", b"image")
    put(c, schema.page, org=org, document=doc, number=1, image=image)
    one, two = [
        registry.register(
            c,
            store,
            org,
            b"example",
            name="reader",
            version=v,
            usage="reader",
            format="onnx",
            resource="cpu",
            source_key=v,
            location_digest=digest(v.encode()),
        )
        for v in ("v1", "baseline")
    ]
    registry.choose(c, org, one)
    job = create(c, user, Submit(operation=uuid4(), kind="read", document=doc), "test")
    registry.choose(c, org, two)
    assert checked(c, user, job.id).model == one
    assert (
        list_tasks(c, user, None, "", None, None, "created", True, 0, 20)["total"] == 1
    )
    with pytest.raises(PermissionError):
        checked(c, other, job.id)
    with pytest.raises(PermissionError):
        create(
            c,
            user,
            Submit(operation=uuid4(), kind="read", document=doc, model=one),
            "test",
        )
    assert claim(c, "reader", ["read"], org, "test") is None
    held = checked(c, user, job.id)
    assert held.state == "held" and held.reason == "permissions"
    assert stop(c, held, "stop") == "cancelled"
    query(c, "UPDATE document SET deleted=true WHERE id=:k", k=doc)
    with pytest.raises(PermissionError):
        checked(c, user, job.id)
    assert (
        list_tasks(c, user, None, "", None, None, "created", True, 0, 20)["total"] == 0
    )


def test_page_keeps_authorized_counts_even_past_end(c, users):
    _, owner, _, _ = users
    user = query(c, "select * from account where id=:i", i=owner).one()
    for sort in (
        "title",
        "total",
        "progress",
        "priority",
        "updated",
        "state",
        "created",
    ):
        result = list_tasks(c, user, None, "", None, "complete", sort, False, 20, 10)
        assert not result["items"] and not sum(result["counts"].values())


def test_context_requires_the_notified_attempt(c, users):
    from wamith_access.tasks import details
    from wamith_access.dispatch import restart_remaining
    from wamith_access.updates import inbox

    org, _, _, admin = users
    query(
        c,
        "INSERT INTO membership(org,account,employee,login,email,active) VALUES(:o,:u,'A','local','',true)",
        o=org,
        u=admin,
    )
    u = query(c, "SELECT * FROM account WHERE id=:a", a=admin).one()
    job = create(c, u, Submit(operation=uuid4(), kind="training"), "start")
    stop(c, job, "cancel")
    first = list(inbox(c, u))[0]
    restart_remaining(c, checked(c, u, job.id), "restart", "retry")
    task = checked(c, u, job.id)
    current = details(c, task)["context"]
    assert current["ordinal"] == 2
    assert (
        details(c, task, notice=first.id)["context"]["attempt"]
        == first.attempt_id
        != current["attempt"]
    )
    with pytest.raises(PermissionError):
        details(c, task, attempt_id=current["attempt"], notice=first.id)
    old = query(
        c,
        "INSERT INTO task_notice(org,owner,task,attempt,kind) VALUES(:o,:u,:t,8,'partial') RETURNING id",
        o=org,
        u=admin,
        t=job.id,
    ).one()
    assert details(c, task, notice=old.id)["context"]["attempt"] is None
