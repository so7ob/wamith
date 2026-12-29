"""Local grants never derive from a directory group or a browser setting."""

from typing import Literal
from fastapi import Request
from pydantic import Field
from .directory import Change
from .core import query, event, revoke

Scope = Literal["review", "finance", "technical", "prepare", "approve", "record"]


class Display(Change):
    dark: bool
    font: int = Field(ge=16, le=28)
    leading: Literal["1.4", "1.65", "1.9", "2.2"]
    batch: Literal[4, 6, 8]
    layout: Literal["both", "text", "original"]
    sync: bool
    boxes: bool
    rail: int = Field(ge=190, le=310)


def comparison():
    return {
        role: {
            "personal": True,
            "models": {"reader": "default", "premium": "grant", "admin": "all"}[role],
            "compare": can_compare(role),
            "administration": role == "admin",
            **{scope: "role" if by_role(role) else "delegation" for scope in Scope.__args__},
        }
        for role in ("reader", "premium", "admin")
    }


def can_compare(role):
    return role in ("premium", "admin")


def by_role(role):
    return role == "admin"


class Policy(Change):
    role: Literal["reader", "premium", "admin"]
    enabled: bool
    scopes: list[Scope]
    models: list[str]
    approval: str = Field(pattern="^[A-Za-z0-9-]{4,60}$")


def grants(c, account):
    return {
        "scopes": [
            x.scope
            for x in query(
                c,
                "SELECT scope FROM local_delegation WHERE account=:a ORDER BY scope",
                a=account,
            )
        ],
        "models": [
            x.model
            for x in query(
                c,
                "SELECT model FROM model_grant WHERE account=:a ORDER BY model",
                a=account,
            )
        ],
    }


def catalog(c, u):
    return [
        dict(x)
        for x in query(
            c,
            """SELECT v.name,v.id,v.version,(d.model IS NOT NULL) AS preferred
        FROM weight_binding b JOIN model_version v ON v.id=b.model
        LEFT JOIN model_default d ON d.model=v.id AND d.usage=b.usage AND d.org=v.org
        WHERE v.org=:o AND b.usage='reader' AND (d.model IS NOT NULL OR :role='admin'
        OR (:role='premium' AND EXISTS(SELECT FROM model_grant g WHERE g.account=:a AND g.model=v.id)))
        ORDER BY v.name,v.id""",
            o=u.org,
            role=u.role,
            a=u.id,
        )
    ]


def permission(c, user, scope):
    if not by_role(user.role) and scope not in grants(c, user.id)["scopes"]:
        raise PermissionError()


def update(c, u, target, policy, trace):
    if u.role != "admin" or target == u.id:
        raise PermissionError()
    prev = query(
        c,
        """SELECT a.role,m.enabled FROM membership m JOIN account a ON a.id=m.account
        WHERE m.org=:o AND a.id=:a FOR UPDATE OF a,m""",
        o=u.org,
        a=target,
    ).first()
    if not prev:
        raise PermissionError()
    if not set(policy.models) <= {v["id"] for v in catalog(c, u)}:
        raise PermissionError()
    before = grants(c, target)
    query(c, "UPDATE account SET role=:role WHERE id=:a", role=policy.role, a=target)
    query(
        c,
        "UPDATE membership SET enabled=:enabled WHERE account=:a",
        enabled=policy.enabled,
        a=target,
    )
    query(c, "DELETE FROM model_grant WHERE account=:a", a=target)
    query(c, "DELETE FROM local_delegation WHERE account=:a", a=target)
    for scope in sorted(set(policy.scopes)):
        query(
            c,
            "INSERT INTO local_delegation(org,account,scope) VALUES(:o,:a,:s)",
            o=u.org,
            a=target,
            s=scope,
        )
    for model in sorted(set(policy.models)):
        query(
            c,
            "INSERT INTO model_grant(org,account,model) VALUES(:o,:a,:m)",
            o=u.org,
            a=target,
            m=model,
        )
    revoke(c, target)
    after = grants(c, target)
    for k in ["models", "scopes"]:
        for item in set(before[k]) ^ set(after[k]):
            event(
                c,
                u.id,
                ("grant." if item in after[k] else "revoke.") + k,
                target,
                trace,
                reason=item,
            )
    event(
        c,
        u.id,
        "policy",
        target,
        trace,
        reason=f"{policy.approval} {prev.role}/{prev.enabled} to {policy.role}/{policy.enabled}",
    )
    return {"revoked": True}


def register(api, actor):
    @api.post("/display")
    def display(r: Request, body: Display):
        """Save only the authenticated account's presentation settings."""
        u = actor(r)
        query(r.state.c, "UPDATE membership SET display=CAST(:value AS jsonb) WHERE org=:o AND account=:a",
              value=body.model_dump_json(), o=u.org, a=u.id)
        event(r.state.c, u.id, "display", u.id, r.state.trace)
        return body

    @api.get("/capabilities")
    def capabilities(r: Request):
        u = actor(r)
        return dict(
            models=catalog(r.state.c, u),
            compare=can_compare(u.role),
            scopes=grants(r.state.c, u.id)["scopes"],
        )

    @api.get("/delegations/{scope}")
    def delegated(r: Request, scope: Scope):
        u = actor(r)
        permission(r.state.c, u, scope)
        event(r.state.c, u.id, "workspace", scope, r.state.trace)
        return {"scope": scope, "granted": True}

    @api.get("/policies")
    def policies(r: Request):
        u = actor(r, True)
        event(r.state.c, u.id, "policies", u.org, r.state.trace)
        return dict(
            models=catalog(r.state.c, u),
            comparison=comparison(),
            members=[
                dict(**row, **grants(r.state.c, row.id))
                for row in query(
                    r.state.c,
                    """SELECT a.id,a.role,a.label,m.enabled,m.employee FROM membership m JOIN account a ON a.id=m.account WHERE m.org=:o ORDER BY m.employee""",
                    o=u.org,
                )
            ],
        )

    @api.post("/members/{account}/policy")
    def change_policy(r: Request, account: str, body: Policy):
        return update(r.state.c, actor(r, True), account, body, r.state.trace)
