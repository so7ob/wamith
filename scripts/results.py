"""Compare identities before counting. Added tests never offset missing ones."""

import csv
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def compare(folder, baseline):
    with baseline.open() as f:
        expected = {r["case"]: r["status"] for r in csv.DictReader(f, delimiter="\t")}
    tree = ET.parse(folder / "results.xml")
    cases = {}
    for case in tree.findall(".//testcase"):
        key = case.attrib["classname"] + "::" + case.attrib["name"]
        assert key not in cases, key
        cases[key] = next(
            (
                child.tag
                for child in case
                if child.tag in {"failure", "error", "skipped"}
            ),
            "pass",
        )
    missing = sorted(expected.keys() - cases.keys())
    extra = sorted(cases.keys() - expected.keys())
    diff = {k: v for k, v in cases.items() if k in expected and expected[k] != v}
    with (folder / "cases.tsv").open("w") as f:
        print("case", "status", sep="\t", file=f)
        for k, v in sorted(cases.items()):
            print(k, v, sep="\t", file=f)
    tally = {
        k: list(cases.values()).count(k)
        for k in ("pass", "failure", "error", "skipped")
    }
    return dict(
        reference=len(expected),
        collected=len(cases),
        executed=len(cases) - tally["skipped"] - tally["error"],
        missing=missing,
        new=extra,
        changes=diff,
        seconds=float(tree.find("testsuite").attrib["time"]),
        **tally,
    )


if __name__ == "__main__":
    out, ref = map(Path, sys.argv[1:])
    summary = {}
    for key, name in [("tests", "restore-lf-clean-tests"), ("web", "restore-raw-web")]:
        summary[key] = compare(out / key, ref / "tests" / name / "cases.tsv")
    summary["status"] = {
        k: int((out / k / "exit").read_text()) if (out / k / "exit").exists() else None
        for k in [
            "web",
            "tests",
            "contract",
            "parity",
            "compat",
            "browser",
            "ml",
            "lab",
            "tables",
            "live",
        ]
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    for k in ("tests", "web"):
        assert not any(
            summary[k][name]
            for name in ["missing", "changes", "failure", "error", "skipped"]
        ), k
    assert all(rc == 0 for rc in summary["status"].values())
    assert (out / "tables/report.json").read_bytes() == (
        ref / "table-independent/report.json"
    ).read_bytes()
    assert (out / "compat/cli.json").read_bytes() == (ref / "cli.json").read_bytes()
    print(
        "PASS",
        summary["tests"]["pass"],
        summary["web"]["pass"],
        sorted(summary["status"]),
    )
