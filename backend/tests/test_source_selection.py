import uuid

import pytest
from pydantic import ValidationError

from wamith_access.tasks import Submit


def test_replacement_requires_source_version_and_attempt():
    payload = dict(
        operation=uuid.uuid4(), kind="read", document="sample", replaces=uuid.uuid4()
    )
    with pytest.raises(ValidationError):
        Submit(**payload)
    payload.update(failed_attempt=uuid.uuid4(), source_version="b" * 64)
    assert Submit(**payload).replaces == payload["replaces"]
    with pytest.raises(ValidationError):
        Submit(**payload, pages=[1, 1])


def test_text_sources_are_explicit_and_exclusive():
    spec = dict(
        operation=uuid.uuid4(), kind="export", document="sample", text_source="ocr"
    )
    with pytest.raises(ValidationError):
        Submit(**spec)
    assert Submit(**spec, source_task=uuid.uuid4()).text_source == "ocr"
    with pytest.raises(ValidationError):
        Submit(**spec, source_task=uuid.uuid4(), revisions={"1": "v"})
    spec["kind"] = "read"
    with pytest.raises(ValidationError):
        Submit(**spec, source_task=uuid.uuid4())
