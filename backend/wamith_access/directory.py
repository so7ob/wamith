"""Administrative matching uses the controlled HR roster and live directory subjects."""

from uuid import uuid4
from typing import Literal
import json
from fastapi import Request
from pydantic import BaseModel, ConfigDict, Field
from .core import query, event, enroll, sha, revoke, verified_rows, bind
from . import providers as p


class Change(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class Branch(Change):
    name: str = Field(min_length=1, max_length=100)
    code: str = Field(pattern="^[a-zA-Z0-9-]{2,18}$")
    id: str | None = None


class Name(Change):
    name: str = Field(min_length=1, max_length=100)


class Status(Change):
    branch: str | None
    active: bool


class Assign(Change):
    branch: str


class Match(Change):
    employee: str = Field(min_length=1, max_length=50)
    provider: Literal["LDAP", "Keycloak"]


class Approval(Match):
    fingerprint: str
    approval: str = Field(pattern="^[A-Za-z0-9-]{4,60}$")


def institution(c, u):
    return {
        "active": query(
            c, "SELECT directory_active FROM installation WHERE org=:org", org=u.org
        )
        .one()
        .directory_active,
        "name": query(c, "SELECT name FROM organization WHERE id=:org", org=u.org)
        .one()
        .name,
        "branches": query(
            c,
            "SELECT id,name,code,active FROM org_branch WHERE org=:org ORDER BY name",
            org=u.org,
        ).all(),
        "members": query(
            c,
            """SELECT a.id,a.label,a.role,m.login,m.employee,m.email,m.branch,m.enabled,m.active,
          (SELECT count(*) FROM document d WHERE d.org=m.org AND d.owner=a.id AND NOT d.deleted
          AND NOT EXISTS(SELECT FROM reconciliation x WHERE x.source=d.source AND x.evidence ? 'page_hold')) AS files
          FROM membership m JOIN account a ON a.id=m.account WHERE m.org=:org ORDER BY m.employee""",
            org=u.org,
        ).all(),
    }


def directory_lock(c, u):
    query(c, "SELECT pg_advisory_xact_lock(hashtextextended(:org,9))", org=u.org)
    return (
        query(c, "SELECT directory_active FROM installation WHERE org=:org", org=u.org)
        .one()
        .directory_active
    )


def set_status(c, u, body, trace):
    # Status applies to the organizational record. It never rewrites a membership.
    parent = directory_lock(c, u)
    if body.branch is not None:
        if body.active and not parent:
            raise ValueError("inactive parent")
        if not query(
            c,
            "UPDATE org_branch SET active=:active WHERE org=:org AND id=:branch RETURNING id",
            active=body.active,
            org=u.org,
            branch=body.branch,
        ).first():
            raise PermissionError()
        scope = "branch"
    else:
        if (
            not body.active
            and query(
                c,
                "SELECT 1 FROM org_branch WHERE org=:org AND active LIMIT 1",
                org=u.org,
            ).first()
        ):
            raise ValueError("active branches")
        query(
            c,
            "UPDATE installation SET directory_active=:active WHERE org=:org",
            org=u.org,
            active=body.active,
        )
        scope = "organization"
    event(
        c,
        u.id,
        scope + (".activate" if body.active else ".deactivate"),
        body.branch or u.org,
        trace,
    )
    return {"active": body.active}


def branch(c, u, change, trace):
    if not change.id and not directory_lock(c, u):
        raise ValueError("inactive parent")
    params = dict(
        org=u.org,
        id=change.id or str(uuid4()),
        name=" ".join(change.name.split()),
        code=change.code.lower(),
    )
    if change.id:
        if not query(
            c,
            "UPDATE org_branch SET name=:name,code=:code WHERE org=:org AND id=:id RETURNING id",
            **params,
        ).first():
            raise PermissionError()
    else:
        query(
            c,
            "INSERT INTO org_branch(org,id,name,code) VALUES(:org,:id,:name,:code)",
            **params,
        )
    event(c, u.id, "branch.edit" if change.id else "branch.add", params["id"], trace)
    return {"id": params["id"]}


def assign(c, u, account, branch, trace):
    if not query(
        c,
        """UPDATE membership SET branch=:b WHERE org=:org AND account=:a
      AND EXISTS(SELECT FROM org_branch WHERE id=:b AND org=:org) RETURNING account""",
        org=u.org,
        a=account,
        b=branch,
    ).first():
        raise PermissionError()
    event(c, u.id, "branch.assign", account, trace, reason=branch)
    return {"ok": True}


def verified(employee, provider=None):
    (person,) = [
        v
        for v in json.loads((p.root() / "roster.json").read_text())
        if v["employee"] == employee
    ]
    ldap, kc = verified_rows(
        person,
        p.directory() if provider in (None, "LDAP") else None,
        p.realm() if provider in (None, "Keycloak") else None,
    )
    return person, ldap, kc


def provision(c, org, employee):
    query(
        c,
        "SELECT pg_advisory_xact_lock(hashtextextended(:key,0))",
        key=org + "/" + employee,
    )
    old = query(
        c,
        "SELECT account FROM membership WHERE org=:o AND employee=:e",
        o=org,
        e=employee,
    ).first()
    if old:
        return old.account
    # A connected installation enrolls against its active provider alone.
    installation = query(
        c, "SELECT provider FROM installation WHERE org=:o FOR SHARE", o=org
    ).first()
    roster = (
        verified(employee, installation.provider)
        if installation
        else verified(employee)
    )
    if not all(row["enabled"] for row in roster[1:] if row is not None):
        raise PermissionError()
    for key, item in zip(("LDAP", "Keycloak"), roster[1:]):
        if item is None:
            continue
        if query(
            c,
            "SELECT 1 FROM identity_review WHERE org=:o AND issuer=:i AND previous=:s",
            o=org,
            i=p.ISSUERS[key],
            s=item["subject"],
        ).first():
            raise ValueError("previously assigned subject")
    return enroll(c, org, *roster)


def reconcile(c, u, account, body, trace):
    provider = body.provider
    issuer = p.ISSUERS[provider]
    target = query(
        c,
        """SELECT i.id,coalesce(i.subject,'') AS subject,m.employee,m.active,m.enabled FROM membership m
        LEFT JOIN identity i ON m.account=i.account AND m.org=i.org
        AND i.provider=:p AND i.issuer=:iss
        WHERE m.org=:org AND m.account=:a FOR UPDATE OF m""",
        org=u.org,
        a=account,
        p=provider,
        iss=issuer,
    ).one_or_none()
    if not target or not target.active or not target.enabled or target.employee != body.employee or account == u.id:
        raise PermissionError()
    person, ldap, kc = verified(body.employee, provider)
    row = ldap if provider == "LDAP" else kc
    subject = row["subject"]
    if not row["enabled"] or not subject:
        raise PermissionError()
    if query(
        c,
        """SELECT 1 FROM identity WHERE org=:org AND issuer=:iss AND subject=:s AND account<>:a
        UNION ALL SELECT 1 FROM identity_review WHERE org=:org AND issuer=:iss AND previous=:s AND account<>:a""",
        org=u.org,
        iss=issuer,
        s=subject,
        a=account,
    ).first():
        raise ValueError("conflicting institutional record")
    fp = sha(
        json.dumps(
            [account, target.id, body.employee, provider, target.subject, subject, u.id]
        )
    )
    if isinstance(body, Approval):
        if fp != body.fingerprint:
            raise ValueError("stale approval")
        query(
            c,
            """INSERT INTO identity_review(id,org,account,actor,provider,issuer,previous,replacement,approval,trace)
            VALUES(:id,:org,:a,:actor,:p,:iss,:old,:new,:ticket,:t)""",
            id=str(uuid4()),
            org=u.org,
            a=account,
            actor=u.id,
            p=provider,
            iss=issuer,
            old=target.subject,
            new=subject,
            ticket=body.approval,
            t=trace,
        )
        if target.id:
            query(
                c,
                "UPDATE identity SET subject=:s,evidence=:e WHERE id=:id",
                s=subject,
                e="directory review " + trace,
                id=target.id,
            )
        else:
            bind(c, account, provider, issuer, subject, "directory review " + trace)
        revoke(c, account)
        event(c, u.id, "identity.approve", account, trace, reason=body.approval)
        return {"ok": True}
    event(c, u.id, "identity.check", account, trace)
    return dict(
        fingerprint=fp,
        changed=target.subject != subject,
        employee=person["employee"],
        old=sha(target.subject)[:12],
        new=sha(subject)[:12],
    )


def public_settings():
    config = p.config()
    return {
        "LDAP": dict(
            configured="base" in config,
            address=p.LDAP,
            base=config.get("base"),
            identifier="entryUUID",
            verify=True,
        ),
        "Keycloak": dict(
            configured="client" in config, issuer=p.ISSUER, client="wamith", pkce="S256"
        ),
    }


def summary(c, u, provider):
    external = p.people(provider)
    roster = json.loads((p.root() / "roster.json").read_text())
    members = query(
        c,
        """SELECT m.account,m.employee,i.subject FROM membership m
        LEFT JOIN identity i ON m.account=i.account AND m.org=i.org AND i.provider=:p AND i.issuer=:iss
        WHERE m.org=:org ORDER BY m.employee""",
        org=u.org,
        p=provider,
        iss=p.ISSUERS[provider],
    ).all()
    rows = []
    for m in members:
        state = "review"
        try:
            (person,) = [v for v in roster if v["employee"] == m.employee]
            if provider == "LDAP":
                (row,) = [v for v in external if v["employee"] == m.employee]
            else:
                (row,) = [v for v in external if v["subject"] == person.get("sub")]
            subject = row["subject"]
            if (
                subject
                and row["enabled"]
                and sum(v["subject"] == subject for v in external) == 1
                and not any(
                    x.subject == subject and x.account != m.account for x in members
                )
            ):
                if not m.subject:
                    state = "unlinked"
                elif m.subject == subject:
                    state = "linked"
        except ValueError:
            pass
        rows.append(dict(id=m.account, employee=m.employee, state=state))
    return {"provider": provider, "members": rows}


def register(api, actor):
    @api.get("/provider/settings")
    def connector_settings(r: Request):
        """Read only the administrator-facing, non-secret connection properties."""
        u = actor(r, True)
        event(r.state.c, u.id, "provider.settings", u.org, r.state.trace)
        return public_settings()

    @api.get("/directory/summary")
    def matching(r: Request, provider: Literal["LDAP", "Keycloak"]):
        """Compare institutional identifiers without disclosing subjects or changing any binding."""
        u = actor(r, True)
        result = summary(r.state.c, u, provider)
        event(r.state.c, u.id, "identity.summary", provider, r.state.trace)
        return result

    @api.get("/directory")
    def info(r: Request):
        u = actor(r, True)
        event(r.state.c, u.id, "directory.read", u.org, r.state.trace)
        return institution(r.state.c, u)

    @api.post("/directory/state")
    def record_status(r: Request, body: Status):
        """Set a directory flag only. Do not revoke accounts or reassign files."""
        return set_status(r.state.c, actor(r, True), body, r.state.trace)

    @api.post("/organization")
    def rename(r: Request, body: Name):
        u = actor(r, True)
        query(
            r.state.c,
            "UPDATE organization SET name=:name WHERE id=:org",
            name=body.name,
            org=u.org,
        )
        event(r.state.c, u.id, "organization.edit", u.org, r.state.trace)
        return {"ok": True}

    @api.post("/branches")
    def change_branch(r: Request, body: Branch):
        return branch(r.state.c, actor(r, True), body, r.state.trace)

    @api.post("/members/{account}/branch")
    def change_affiliation(r: Request, account: str, body: Assign):
        return assign(r.state.c, actor(r, True), account, body.branch, r.state.trace)

    @api.post("/members/{account}/check")
    def check(r: Request, account: str, body: Match):
        return reconcile(r.state.c, actor(r, True), account, body, r.state.trace)

    @api.post("/members/{account}/approve")
    def approve(r: Request, account: str, body: Approval):
        return reconcile(r.state.c, actor(r, True), account, body, r.state.trace)

    @api.post("/enroll")
    def add(r: Request, body: Match):
        u = actor(r, True)
        a = provision(r.state.c, u.org, body.employee)
        event(r.state.c, u.id, "provision", a, r.state.trace)
        return {"id": a}
