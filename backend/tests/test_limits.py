from datetime import datetime, timezone
import pytest
from wamith_access.limits import Policy, window


@pytest.mark.parametrize(
    "hour,expected",
    [(0, True), (4, True), (5, False), (19, False), (20, True), (23, True)],
)
def test_cross_midnight(hour, expected):
    assert (
        window(
            Policy(start="20:00", end="05:00"),
            datetime(2026, 1, 1, hour, tzinfo=timezone.utc),
        )
        == expected
    )


def test_timezone():
    assert window(
        Policy(start="20:00", end="05:00", zone="Asia/Aden"),
        datetime(2026, 1, 1, 17, tzinfo=timezone.utc),
    )
    with pytest.raises(ValueError):
        Policy(zone="Invalid/Zone")
