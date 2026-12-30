import json
from types import SimpleNamespace

from wamith_access import health


def test_dead_and_partial_workers_do_not_report_ready(monkeypatch):
    monkeypatch.setenv("WAMITH_SLOTS", "reader,exporter")
    monkeypatch.setattr(health, "device", lambda now: {})
    monkeypatch.setattr(health, "reports", {})
    clock = [100.0]
    monkeypatch.setattr(health.time, "time", lambda: clock[0])
    sample = dict(
        instance="a" * 32, pid=80, rss=1400, cpu_seconds=4, started=99, measured=100
    )
    items = []

    def state():
        return health.snapshot(items)["processing"]["state"]

    assert state() == "disconnected"
    for name in ["reader", "exporter"]:
        items.append(SimpleNamespace(name=name, responding=True))
        health.observe(
            SimpleNamespace(headers={"x-wamith-sample": json.dumps(sample)}), name
        )
        assert state() == ("degraded" if name == "reader" else "ready")
    clock[0] += 16
    assert state() == "disconnected"
