"""Isolate the studio test suite from live OCR and training jobs."""

import pytest


@pytest.fixture(autouse=True)
def isolated_compute_lock(tmp_path, monkeypatch):
    from web.api import configuration

    monkeypatch.setattr(configuration, "RESOURCE_LOCK", tmp_path / "test-compute.lock")
