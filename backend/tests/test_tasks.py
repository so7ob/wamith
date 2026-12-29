import pytest
from uuid import uuid4
from wamith_access.tasks import historical, Submit


@pytest.mark.parametrize(
    "old,state",
    [
        ("pending", "waiting"),
        ("paused", "partial"),
        ("completed", "complete"),
        ("أُوقفت", "cancelled"),
        ("unmapped", "unresolved"),
    ],
)
def test_old_status(old, state):
    assert historical(old) == state


def test_distinct_scopes():
    with pytest.raises(ValueError):
        Submit(operation=uuid4(), kind="read", document="x", pages=[2, 2])
    with pytest.raises(ValueError):
        Submit(operation=uuid4(), kind="training", pages=[3])
    assert Submit(operation=uuid4(), kind="training").document is None


def test_single_retry_keeps_following_steps_pending(c, users, tmp_path):
    from wamith_access.tasks import create, details, row_for
    from wamith_access.core import query
    from wamith_access.dispatch import claim, fail, restart_remaining
    from wamith_access.updates import operations

    org, _, _, admin = users
    query(
        c,
        "INSERT INTO membership (org,account,employee,login,email,active) VALUES(:o,:u,'TEST','sample','',true)",
        o=org,
        u=admin,
    )
    actor = query(c, "SELECT * FROM account WHERE id=:a", a=admin).one()
    task = create(c, actor, Submit(operation=uuid4(), kind="training", steps=3), "one")
    lease = claim(c, "slot", ["training"], org, "two")
    unit = query(
        c, "SELECT * FROM task_unit WHERE id=:i", i=lease["lease"]["unit"]
    ).one()
    fail(c, row_for(c, task.id), unit, "timeout", "three")
    assert restart_remaining(c, row_for(c, task.id), "four", "retry", 1) == 1
    next_job = claim(c, "slot", ["training"], org, "five")
    assert next_job["number"] == 1 and next_job["lease"]["generation"] == 2
    assert [v.state for v in details(c, row_for(c, task.id))["units"]] == [
        "leased",
        "pending",
        "pending",
    ]
    errors = operations(c, org, "", level="error")
    assert {x.code for x in errors} == {"timeout", "failed"}
    assert all(x.level == "error" for x in errors)
