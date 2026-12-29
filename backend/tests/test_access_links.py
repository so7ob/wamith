from types import SimpleNamespace as Row
import pytest
from sqlalchemy.exc import IntegrityError
from wamith_data.library import put
from wamith_data import schema as t
from wamith_access import directory as d, core


def test_conflict_and_relink(c, users, monkeypatch):
    org, _, _, admin = users
    u = Row(id=admin, org=org)
    core.query(c, "INSERT INTO installation(org,provider) VALUES(:org,'LDAP')", org=org)
    kc = dict(subject="s1", enabled=True)
    ldap = dict(
        login="x",
        label="Shared",
        email="test@example.test",
        employee="1",
        enabled=True,
        subject="old",
    )
    person = dict(employee="1", sub="s1")
    a = core.enroll(c, org, person, ldap, kc)
    core.enroll(
        c,
        org,
        dict(employee="2", sub="s2"),
        {**ldap, "subject": "other", "employee": "2"},
        dict(subject="s2"),
    )
    monkeypatch.setattr(d, "verified", lambda e, provider: (person, ldap, kc))

    def review(model):
        return d.reconcile(c, u, a, model, "trace")

    m = d.Match(provider="LDAP", employee="1")
    with pytest.raises(PermissionError):
        review(d.Match(provider="LDAP", employee="2"))
    ldap["subject"] = "other"
    with pytest.raises(ValueError):
        review(m)
    ldap["subject"] = "next"
    match = review(m)
    assert match["changed"]
    approval = d.Approval(
        **m.model_dump(), approval="AP-42", fingerprint=match["fingerprint"]
    )
    assert review(approval)["ok"]
    with pytest.raises(ValueError):
        review(approval)
    assert (
        core.query(c, "SELECT previous,replacement FROM identity_review").one().previous
        == "old"
    )
    ldap.update(label="changed", email="other@example.test")
    assert d.provision(c, org, "1") == a
    assert not review(m)["changed"]


def test_branch_constraints(c, users):
    org, a, _, admin = users
    core.query(c, "INSERT INTO installation(org,provider) VALUES(:o,'LDAP')", o=org)
    u = Row(id=admin, org=org)
    key = d.branch(c, u, d.Branch(name="East", code="AB"), "trace")["id"]
    for code, name in [("Ab", "other"), ("CD", "east")]:
        with pytest.raises(IntegrityError), c.begin_nested():
            d.branch(c, u, d.Branch(name=name, code=code), "trace")
    assert (
        d.branch(c, u, d.Branch(id=key, name="Central", code="AB"), "trace")["id"]
        == key
    )
    with pytest.raises(PermissionError):
        d.branch(
            c,
            Row(id=a, org=put(c, t.organization, name="Other")),
            d.Branch(id=key, name="West", code="CD"),
            "trace",
        )


def test_concurrent_enrollment(db, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    with db.begin() as c:
        org = put(c, t.organization, name="Concurrent")
    barrier = Barrier(2)
    data = (
        dict(employee="1", sub="s1"),
        dict(
            login="new",
            label="New",
            email="test@example.test",
            employee="1",
            enabled=True,
            subject="l1",
        ),
        dict(subject="s1", enabled=True),
    )
    monkeypatch.setattr(d, "verified", lambda employee: data)

    def run(_):
        with db.begin() as c:
            barrier.wait(timeout=10)
            return d.provision(c, org, "1")

    with ThreadPoolExecutor(2) as pool:
        a, b = pool.map(run, range(2))
    assert a == b
    with db.begin() as c:
        assert (
            len(core.query(c, "SELECT * FROM account WHERE org=:o", o=org).all()) == 1
        )
        assert (
            len(core.query(c, "SELECT * FROM identity WHERE org=:o", o=org).all()) == 2
        )


def test_directory_status_does_not_remove_memberships(c, users):
    org, a, _, admin = users
    u = Row(org=org, id=admin)
    core.query(c, "INSERT INTO installation(org,provider) VALUES(:o,'LDAP')", o=org)
    core.query(
        c,
        "INSERT INTO membership(org,account,employee,login,email,active) VALUES(:o,:a,'A','a','a@test',true)",
        o=org,
        a=a,
    )
    branch = d.branch(c, u, d.Branch(name="One", code="aa"), "trace")["id"]
    d.assign(c, u, a, branch, "trace")
    original = d.institution(c, u)

    def state(key, active):
        return d.set_status(c, u, d.Status(branch=key, active=active), "request")

    with pytest.raises(ValueError):
        state(None, False)
    state(branch, False)
    state(None, False)
    assert not d.institution(c, u)["active"]
    with pytest.raises(ValueError):
        state(branch, True)
    with pytest.raises(ValueError):
        d.branch(c, u, d.Branch(name="Two", code="bb"), "trace")
    state(None, True)
    state(branch, True)
    assert original == d.institution(c, u)


def test_preview_only_exposes_allowlisted_settings_and_verified_subjects(
    c, users, monkeypatch, tmp_path
):
    import json
    from wamith_access import providers as p

    org, _, _, admin = users
    u = Row(org=org, id=admin)
    core.query(c, "INSERT INTO installation(org,provider) VALUES(:o,'LDAP')", o=org)
    ldap = dict(
        login="x",
        label="Same",
        employee="A",
        enabled=True,
        subject="id1",
        email="a@test",
    )
    roster = [dict(employee="A", sub="one"), dict(employee="B", sub="two")]
    other = {**ldap, "employee": "B", "subject": "id2"}
    core.enroll(c, org, roster[0], ldap, dict(subject="one"))
    core.enroll(c, org, roster[1], other, None)
    (tmp_path / "roster.json").write_text(json.dumps(roster))
    monkeypatch.setattr(p, "root", lambda: tmp_path)
    monkeypatch.setattr(
        p, "config", lambda: dict(client="hidden", base="dc=sample", extra="hidden")
    )
    monkeypatch.setattr(
        p,
        "people",
        lambda name: (
            [ldap, {**other, "subject": "id1"}]
            if name == "LDAP"
            else [dict(subject="one", enabled=True), dict(subject="two", enabled=True)]
        ),
    )
    settings = d.public_settings()
    assert "hidden" not in str(settings) and "entryUUID" in str(settings)
    summary = d.summary(c, u, "Keycloak")
    assert [r["state"] for r in summary["members"]] == ["linked", "unlinked"]
    assert "id1" not in str(summary) and "id2" not in str(summary)
    assert d.summary(c, u, "LDAP")["members"][1]["state"] == "review"
