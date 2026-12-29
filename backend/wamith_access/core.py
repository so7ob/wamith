"""Server-side identity and transaction boundaries."""

import hashlib, json, secrets
from sqlalchemy import text
from wamith_data import schema as t
from wamith_data.library import put, bind
from . import providers as p


def sha(value):
    return hashlib.sha256(value.encode()).hexdigest()


def query(c, sql, **v):
    return c.execute(text(sql), v).mappings()


def setting(c, lock=False):
    return query(
        c, "SELECT * FROM installation" + (" FOR UPDATE" if lock else "")
    ).one()


def event(c, actor, action, reference, trace, result="ok", reason=""):
    query(
        c,
        """INSERT INTO access_event(org,actor,action,reference,result,reason,trace)
    SELECT org,:actor,:action,:ref,:result,:reason,:trace FROM installation RETURNING id""",
        actor=actor,
        action=action,
        ref=reference,
        result=result,
        reason=reason,
        trace=trace,
    ).one()


def verified_rows(person, directory=None, realm=None):
    ldap = kc = None
    if directory is not None:
        (ldap,) = [u for u in directory if u["employee"] == person["employee"]]
    if realm is not None:
        if not person.get("sub"):
            raise ValueError("missing approved subject")
        (kc,) = [u for u in realm if u["subject"] == person["sub"]]
    return ldap, kc


def enroll(c, org, person, ldap, kc, role="reader", provider=None):
    if ldap is not None and (
        person["employee"] != ldap["employee"] or not ldap["subject"]
    ):
        raise ValueError("unverified directory employee")
    if kc is not None and (not kc["subject"] or kc["subject"] != person.get("sub")):
        raise ValueError("unverified realm subject")
    profile = kc if provider == "Keycloak" or ldap is None else ldap
    if not profile:
        raise ValueError("missing active identity")
    account = put(c, t.account, org=org, label=profile["label"], role=role)
    for issuer, row in [("LDAP", ldap), ("Keycloak", kc)]:
        if row is None:
            continue
        bind(
            c,
            account,
            issuer,
            p.ISSUERS[issuer],
            row["subject"],
            "controlled institutional roster",
        )
    query(
        c,
        """INSERT INTO membership(org,account,employee,login,email,active)
        VALUES(:org,:a,:e,:l,:m,:ok)""",
        org=org,
        a=account,
        e=person["employee"],
        l=profile["login"],
        m=profile["email"],
        ok=profile["enabled"],
    )
    return account


def bootstrap(c, employee, *, pair=False, nominee_only=False):
    query(c, "SELECT pg_advisory_xact_lock(45001)")
    if query(c, "SELECT org FROM installation").first():
        raise ValueError("already initialized")
    roster = json.loads((p.root() / "roster.json").read_text())
    active = p.config().get("initial", "LDAP")
    if active not in p.ISSUERS:
        raise ValueError("unknown provider")
    directory = p.directory() if active == "LDAP" or pair else None
    realm = p.realm() if active == "Keycloak" or pair else None
    org = put(c, t.organization, name="مختبر وميض")
    query(
        c,
        "INSERT INTO installation(org,provider) VALUES(:org,:active)",
        org=org,
        active=active,
    )
    admin = None
    for person in roster:
        first = person["employee"] == employee
        if nominee_only and not first:
            continue
        ldap, kc = verified_rows(person, directory, realm)
        a = enroll(c, org, person, ldap, kc, "admin" if first else "reader", active)
        if first and all(row["enabled"] for row in (ldap, kc) if row is not None):
            admin = a
    if not admin:
        raise PermissionError()
    event(
        c,
        None,
        "bootstrap",
        admin,
        t.uid(),
        reason="verified roster and offline nomination",
    )


def revoke(c, account):
    query(c, "DELETE FROM web_session WHERE account=:a", a=account)


def principal(c, raw, admin=False):
    row = query(
        c,
        """SELECT a.id,a.org,a.label,a.role,m.login,m.email,m.employee,i.provider,i.generation,m.display,(SELECT name FROM organization WHERE id=i.org) AS organization,(SELECT name FROM org_branch WHERE id=m.branch AND org=i.org) as branch
      FROM installation i JOIN membership m ON m.org=i.org JOIN account a ON a.id=m.account
      JOIN web_session s ON s.org=a.org AND s.account=a.id
      WHERE m.enabled AND m.active AND s.expires>now() AND s.generation=i.generation
      AND s.digest=:d FOR SHARE OF a,m,s,i""",
        d=sha(raw),
    ).first()
    if not row or (admin and row.role != "admin"):
        raise PermissionError()
    return row


def session(c, provider, subject, trace):
    i = setting(c)
    row = query(
        c,
        """SELECT a.account FROM membership a JOIN identity u ON u.account=a.account
    WHERE a.org=:org AND u.provider=:p AND u.issuer=:issuer AND u.subject=:sub AND a.enabled AND a.active
    FOR SHARE OF a,u""",
        org=i.org,
        p=provider,
        issuer=p.ISSUERS[provider],
        sub=subject,
    ).first()
    if i.provider != provider or not row:
        raise PermissionError()
    raw = secrets.token_urlsafe(40)
    query(
        c,
        "INSERT INTO web_session(digest,org,account,generation) VALUES(:d,:org,:a,:g)",
        d=sha(raw),
        org=i.org,
        a=row.account,
        g=i.generation,
    )
    event(c, row.account, "login", provider, trace)
    return raw


def overview(c, provider, broken=False):
    external = p.people(provider, broken)
    known = query(
        c,
        """SELECT a.account,u.subject,a.employee FROM membership a
        JOIN installation i ON i.org=a.org LEFT JOIN identity u ON u.account=a.account AND u.org=a.org
        AND u.provider=:p AND u.issuer=:issuer ORDER BY a.account""",
        p=provider,
        issuer=p.ISSUERS[provider],
    ).all()
    updates = []
    for entry in known:
        matches = [
            r for r in external if entry.subject and r["subject"] == entry.subject
        ]
        if len(matches) > 1:
            raise PermissionError()
        e = matches[0] if matches else {}
        ok = bool(
            e.get("enabled") and e.get("employee", entry.employee) == entry.employee
        )
        updates.append(
            dict(
                account=entry.account,
                ok=ok,
                login=e.get("login"),
                email=e.get("email"),
                label=e.get("label"),
            )
        )
    return updates, sha(json.dumps(updates, sort_keys=True))


def activate(c, user, target, trace, ticket=None):
    i = setting(c, True)
    if not ticket and target != i.provider:
        raise PermissionError()
    rows, digest = overview(c, target)
    if (
        ticket
        and not query(
            c,
            """DELETE FROM connector_preview WHERE actor=:a AND id=:t
    AND digest=:d AND generation=:g AND provider=:p AND expires>now() RETURNING id""",
            a=user.id,
            t=ticket,
            d=digest,
            g=i.generation,
            p=target,
        ).first()
    ):
        raise PermissionError()
    if not any(x["account"] == user.id and x["ok"] for x in rows):
        raise PermissionError()
    for row in rows:
        query(
            c,
            "UPDATE membership SET active=:ok,login=coalesce(:login,login),email=coalesce(:email,email) WHERE account=:account",
            **row,
        )
        if row["label"]:
            query(c, "UPDATE account SET label=:label WHERE id=:account", **row)
        if not row["ok"]:
            revoke(c, row["account"])
    if i.provider != target:
        query(
            c, "UPDATE installation SET provider=:p,generation=generation+1", p=target
        )
        query(c, "DELETE FROM web_session WHERE org=:org", org=i.org)
        query(c, "DELETE FROM oidc_flow")
    event(c, user.id, "switch" if ticket else "sync", target, trace)
    return {"changed": i.provider != target, "checked": len(rows)}


if __name__ == "__main__":
    import argparse
    from wamith_data.database import engine, migrate

    parser = argparse.ArgumentParser()
    parser.add_argument("--nominate", required=True)
    parser.add_argument(
        "--pair",
        action="store_true",
        help="Explicitly verify and link both configured directories during initial import",
    )
    parser.add_argument(
        "--nominee-only",
        action="store_true",
        help="Initialize just the nominated administrator",
    )
    args = parser.parse_args()
    migrate()
    with engine().begin() as c:
        bootstrap(c, args.nominate, pair=args.pair, nominee_only=args.nominee_only)
