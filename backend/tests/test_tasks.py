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
