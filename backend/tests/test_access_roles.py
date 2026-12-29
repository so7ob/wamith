import pytest
from wamith_access import roles as r, core
from wamith_data.library import principal


def test_local_policy_and_delegation(c, users):
    org, a, _, admin = users
    u = principal(c, admin)
    core.query(c, "INSERT INTO installation(org,provider) VALUES(:o,'LDAP')", o=org)
    core.query(
        c,
        "INSERT INTO membership(org,account,employee,login,email,active) VALUES(:o,:a,'1','A','a@example.test',true)",
        o=org,
        a=a,
    )
    policy = r.Policy(
        role="premium", enabled=True, scopes=["review"], models=[], approval="LAB-53"
    )
    for who, subject in [(a, a), (a, admin), (admin, admin)]:
        with pytest.raises(PermissionError):
            r.update(c, principal(c, who), subject, policy, "trace")
    core.query(
        c,
        "INSERT INTO web_session(digest,org,account,generation) VALUES('x',:o,:a,1)",
        o=org,
        a=a,
    )
    r.update(c, u, a, policy, "trace")
    assert not core.query(
        c, "SELECT account FROM web_session WHERE account=:a", a=a
    ).all()
    assert principal(c, a).role == "premium"
    r.permission(c, principal(c, a), "review")
    with pytest.raises(PermissionError):
        r.permission(c, principal(c, a), "finance")
    r.update(
        c,
        u,
        a,
        policy.model_copy(update=dict(scopes=[], role="reader", enabled=False)),
        "trace",
    )
    with pytest.raises(PermissionError):
        r.permission(c, principal(c, a), "review")
    assert (
        not core.query(c, "SELECT enabled FROM membership WHERE account=:a", a=a)
        .one()
        .enabled
    )
    assert (
        len(
            core.query(
                c,
                "SELECT id FROM access_event WHERE reference=:a AND action='policy'",
                a=a,
            ).all()
        )
        == 2
    )


def test_independent_statement_delegations(c, users):
    org, a, _, admin = users
    core.query(c, "INSERT INTO installation(org,provider) VALUES(:o,'LDAP')", o=org)
    core.query(
        c,
        "INSERT INTO membership(org,account,employee,login,email,active) VALUES(:o,:a,'1','A','a@example.test',true)",
        o=org,
        a=a,
    )
    scopes = ("finance", "prepare", "approve", "record")
    for selected in scopes:
        change = r.Policy(
            role="reader", enabled=True, scopes=[selected], models=[], approval="LAB-31"
        )
        r.update(c, principal(c, admin), a, change, "trace")
        for check in scopes:
            if selected == check:
                r.permission(c, principal(c, a), check)
            else:
                with pytest.raises(PermissionError):
                    r.permission(c, principal(c, a), check)
