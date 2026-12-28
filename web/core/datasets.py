"""Detect identical image files shared across labeled dataset splits."""

import hashlib
from pathlib import Path


def labeled_images(folder):
    folder = Path(folder)
    labels = folder / "labels.tsv"
    if not labels.is_file():
        return
    for line in labels.read_text(encoding="utf-8-sig").splitlines():
        if "\t" not in line:
            continue
        name, _ = line.split("\t", 1)
        path = (folder / name).resolve()
        if path.is_file():
            yield path


def file_digest(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.digest()


def assert_disjoint(training, heldout):
    """Check known splits by exact image bytes, even when copied under another name."""
    from collections import defaultdict

    reference_by_size = defaultdict(list)
    for folder in heldout:
        for path in labeled_images(folder):
            reference_by_size[path.stat().st_size].append(path)
    if not reference_by_size:
        return
    hashes = {}
    for folder in training:
        for path in labeled_images(folder):
            size = path.stat().st_size
            refs = reference_by_size.get(size)
            if not refs:
                continue
            if size not in hashes:
                hashes[size] = {file_digest(ref): ref for ref in refs}
            if file_digest(path) in hashes[size]:
                raise ValueError(f"صورة تدريب مطابقة لصورة تحقق أو اختبار. {path.name}")
