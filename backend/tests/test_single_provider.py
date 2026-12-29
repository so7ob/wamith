import json
import pytest
from wamith_access import providers as p, core, directory
from wamith_data.library import put
from wamith_data import schema as t


@pytest.mark.parametrize("provider", ["LDAP", "Keycloak"])
@pytest.mark.parametrize("method", ["bootstrap", "enroll"])
def test_no_secondary_connector(c, monkeypatch, tmp_path, provider, method):
    employee = "X1"
    row = dict(
        login="reader",
        label="Shared",
        employee=employee,
        email="test@example.test",
        enabled=True,
        subject="single",
    )
    roster = dict(employee=employee)
    if provider == "Keycloak":
        roster["sub"] = "single"
        del row["employee"]
    (tmp_path / "roster.json").write_text(json.dumps([roster]))
    (tmp_path / "connector.json").write_text(json.dumps(dict(initial=provider)))
    monkeypatch.setattr(p, "root", lambda: tmp_path)

    def unused(*args, **kwargs):
        pytest.fail("unconfigured provider contacted")

    for name, kind in [("directory", "LDAP"), ("realm", "Keycloak")]:
        monkeypatch.setattr(
            p, name, (lambda *args, **kwargs: [row]) if provider == kind else unused
        )
    if method == "bootstrap":
        core.bootstrap(c, employee)
        assert core.setting(c).provider == provider
    else:
        org = put(c, t.organization, name="test")
        core.query(
            c, "INSERT INTO installation(org,provider) VALUES(:o,:p)", o=org, p=provider
        )
        directory.provision(c, org, employee)
    a = core.query(
        c, "SELECT provider,account FROM identity WHERE org=:o", o=core.setting(c).org
    ).one()
    assert a.provider == provider
    assert (
        core.principal(c, core.session(c, provider, "single", "event")).id == a.account
    )
    assert directory.provision(c, core.setting(c).org, employee) == a.account
