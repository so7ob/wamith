"""Positive allowlist for the offline runtime distribution."""

import hashlib
import json
import sys
import zipfile
from pathlib import Path

wheel = Path(sys.argv[1])
with zipfile.ZipFile(wheel) as z:
    names = z.namelist()
    assert len(names) == len(set(names)) and not z.testzip()
    for n in names:
        p = Path(n)
        assert ".." not in p.parts and not p.is_absolute()
        if p.parts[0].endswith(".dist-info"):
            assert p.name in {
                "WHEEL",
                "METADATA",
                "RECORD",
                "LICENSE",
                "NOTICE",
                "top_level.txt",
                "entry_points.txt",
            }
        elif p.suffix == ".py":
            assert p.parts[0] in {
                "web",
                "waraqa",
                "wamith_engine",
                "train",
                "eval",
                "data",
            }
            assert (
                not p.name.startswith("test_")
                and "competitors" not in n
                and "verify_openwebui" not in n
            )
        else:
            assert n in {
                "data/benchmark_exclusions.bin.gz",
                "wamith_engine/baseline.json",
                "wamith_engine/page.schema.json",
            } or (str(p.parent) == "web/assets" and p.suffix == ".js"), n
    for n in [
        "waraqa/_resources.py",
        "data/corpus_text.py",
        "web/assets/reader.js",
        "train/reader.py",
        "web/main.py",
        "web/api/server.py",
        "wamith_engine/__main__.py",
        "wamith_engine/page.schema.json",
    ]:
        assert n in names, n
    assert all(
        any(n.endswith("/" + key) for n in names) for key in ["LICENSE", "NOTICE"]
    )
    print(
        json.dumps(
            dict(
                sha256=hashlib.file_digest(wheel.open("rb"), "sha256").hexdigest(),
                paths=sorted(names),
            ),
            indent=2,
        )
    )
