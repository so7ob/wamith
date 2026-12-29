"""Private installation defaults, decimal bytes, non-preemptive work units."""

from decimal import Decimal
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from fastapi import Request
from pydantic import Field, field_validator
from .directory import Change
from .core import query as q, event
from wamith_data.storage import lock

BLOCK = 65536
GB = 10**9


class Limits(Change):
    gb: int = Field(ge=1, le=100000)
    pages: int = Field(ge=1, le=1000000)
    parallel: int = Field(ge=1, le=100)


class Policy(Change):
    reader: Limits = Limits(gb=10, pages=200, parallel=2)
    premium: Limits = Limits(gb=25, pages=500, parallel=3)
    admin: Limits = Limits(gb=50, pages=2000, parallel=5)
    rotate: bool = True
    alert: bool = True
    order: Literal["interactive", "fifo"] = "interactive"
    start: str = Field("00:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    end: str = Field("00:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    zone: str = "UTC"
    pause: bool = True
    threshold: int = Field(3, ge=1, le=1000)

    @field_validator("zone")
    @classmethod
    def zone_exists(cls, v):
        try:
            ZoneInfo(v)
        except ZoneInfoNotFoundError:
            raise ValueError("timezone") from None
        return v


class Budget(Change):
    account: str = Field(max_length=80)
    gb: Decimal | None = Field(ge=0, le=100000, decimal_places=9)


def policy(c, org):
    value = q(
        c,
        "SELECT settings FROM queue_policy WHERE org=:o ORDER BY id DESC LIMIT 1",
        o=org,
    ).first()
    return Policy(**value.settings) if value else Policy()


def window(p, at):
    now = at.astimezone(ZoneInfo(p.zone)).strftime("%H:%M")
    if p.start < p.end:
        return p.start <= now < p.end
    return now >= p.start or now < p.end


def balance(c, org, owner, p=None):
    r = q(
        c,
        """SELECT a.role,m.limit_bytes,m.warned,
 (SELECT coalesce(sum(n),0)::bigint FROM (SELECT max(size) n FROM artifact WHERE owner=:a AND org=:o GROUP BY digest) f) AS used,
 (SELECT coalesce(sum(size),0)::bigint FROM artifact WHERE owner=:a AND org=:o) AS physical,
 (SELECT coalesce(sum(reserved),0)::bigint FROM task WHERE owner=:a AND org=:o) AS reserved
 FROM membership m JOIN account a ON a.id=m.account WHERE m.org=:o AND a.id=:a""",
        a=owner,
        o=org,
    ).first()
    if not r:
        raise PermissionError()
    cap = (
        r.limit_bytes
        if r.limit_bytes is not None
        else getattr(p or policy(c, org), r.role).gb * GB
    )
    return dict(
        **r, account=owner, limit=cap, available=max(0, cap - r.used - r.reserved)
    )


def warn(c, org, owner):
    p = policy(c, org)
    b = balance(c, org, owner, p)
    full = b["used"] * 5 >= 4 * b["limit"] and p.alert
    if full != b["warned"]:
        q(c, "UPDATE membership SET warned=:f WHERE account=:a", f=full, a=owner)
        if full:
            q(
                c,
                """INSERT INTO task_notice(org,owner,kind)
    SELECT org,account,'quota' FROM membership WHERE account=:a AND coalesce((notify->>'quota')::boolean,true)""",
                a=owner,
            )


def reserve(c, row, n, new=False):
    lock(c, "budget/" + row.owner)
    p = policy(c, row.org)
    b = balance(c, row.org, row.owner, p)
    size = n * BLOCK
    if size > b["available"] + row.reserved:
        raise ValueError("capacity")
    if new and row.kind == "read":
        today = (
            q(
                c,
                """SELECT coalesce(sum(jsonb_array_length(settings->'scope')),0) AS pages FROM task
      WHERE owner=:a AND kind='read' AND (created AT TIME ZONE :z)::date=(now() AT TIME ZONE :z)::date""",
                a=row.owner,
                z=p.zone,
            )
            .one()
            .pages
        )
        if today > getattr(p, b["role"]).pages:
            raise ValueError("daily limit")
    q(c, "UPDATE task SET reserved=:w WHERE id=:k", w=size, k=row.id)


def consume(c, row, size, digest):
    lock(c, "budget/" + row.owner)
    b = balance(c, row.org, row.owner)
    duplicate = q(
        c,
        "SELECT id FROM artifact WHERE org=:o AND owner=:a AND digest=:h",
        o=row.org,
        a=row.owner,
        h=digest,
    ).first()
    left = max(0, row.reserved - BLOCK)
    if (
        b["used"] + b["reserved"] - row.reserved + left + (0 if duplicate else size)
        > b["limit"]
    ):
        return False
    q(c, "UPDATE task SET reserved=:w WHERE id=:k", w=left, k=row.id)
    return True


def choose(c, org, queues):
    p = policy(c, org)
    now = q(c, "SELECT clock_timestamp() AS ts").one().ts
    pressure = (
        q(
            c,
            "SELECT count(*) AS n FROM task WHERE org=:o AND kind<>'training' AND state IN ('waiting','running')",
            o=org,
        )
        .one()
        .n
    )
    training = window(p, now) and (not p.pause or pressure < p.threshold)
    if "training" in queues:
        q(
            c,
            """UPDATE task SET reason=:why WHERE org=:o AND kind='training' AND state IN ('waiting','running')
    AND NOT EXISTS(SELECT FROM task_unit n WHERE n.task=task.id AND n.state='leased')""",
            o=org,
            why="queue" if training else "pressure" if window(p, now) else "window",
        )
    if not training:
        queues = [k for k in queues if k != "training"]
    if not queues:
        return None
    candidates = q(
        c,
        """WITH leases AS (SELECT task,max(at) AS served FROM task_event WHERE code='leased' GROUP BY task),
 turns AS (SELECT owner,max(served) AS last FROM leases JOIN task t ON t.id=leases.task WHERE org=:o GROUP BY owner),
 busy AS (SELECT owner,count(*) AS active FROM task_unit n JOIN task t ON t.id=n.task WHERE n.state='leased' GROUP BY owner)
 SELECT t.id,a.role,coalesce(b.active,0) AS active FROM task t JOIN account a ON a.id=t.owner
 LEFT JOIN leases l ON l.task=t.id LEFT JOIN turns ON turns.owner=t.owner LEFT JOIN busy b ON b.owner=t.owner
 WHERE t.org=:o AND t.kind=ANY(:kinds) AND t.state IN ('waiting','running')
 AND EXISTS(SELECT FROM task_unit n WHERE n.task=t.id AND state='pending')
 AND NOT EXISTS(SELECT FROM task_unit n WHERE n.task=t.id AND state='leased')
 ORDER BY CASE WHEN :fifo THEN 0 WHEN coalesce(l.served,t.created)<now()-interval '60 seconds' THEN -1
 WHEN t.kind='read' THEN 0 WHEN t.kind='training' THEN 2 ELSE 1 END,
 CASE WHEN :rotate THEN turns.last END NULLS FIRST,
 CASE WHEN :fifo OR coalesce(l.served,t.created)<now()-interval '60 seconds' THEN 0 ELSE t.priority END DESC,
 CASE WHEN :rotate THEN l.served END NULLS FIRST,t.created,t.id""",
        o=org,
        kinds=queues,
        fifo=p.order == "fifo",
        rotate=p.rotate,
    )
    for item in candidates:
        if item.active >= getattr(p, item.role).parallel:
            continue
        row = q(
            c,
            "SELECT * FROM task WHERE id=:k AND state IN ('waiting','running') FOR UPDATE SKIP LOCKED",
            k=item.id,
        ).first()
        if row:
            return row
    return None


def register(api, actor):
    @api.get("/budget")
    def usage(r: Request, account: str | None = None):
        u = actor(r)
        if account and account != u.id and u.role != "admin":
            raise PermissionError()
        event(r.state.c, u.id, "task.budget", account or u.id, r.state.trace)
        return balance(r.state.c, u.org, account or u.id)

    @api.post("/budget")
    def budget(r: Request, body: Budget):
        u = actor(r, True)
        c = r.state.c
        lock(c, "budget/" + body.account)
        old = balance(c, u.org, body.account)
        cap = int(body.gb * GB) if body.gb is not None else None
        q(
            c,
            "UPDATE membership SET limit_bytes=:n WHERE account=:a AND org=:o",
            a=body.account,
            o=u.org,
            n=cap,
        )
        event(
            c,
            u.id,
            "task.budget.set",
            body.account,
            r.state.trace,
            reason=str(old["limit_bytes"]) + " → " + str(cap),
        )
        warn(c, u.org, body.account)
        return balance(c, u.org, body.account)

    @api.get("/policy")
    def read_policy(r: Request):
        u = actor(r, True)
        event(r.state.c, u.id, "task.policy", u.org, r.state.trace)
        return policy(r.state.c, u.org)

    @api.post("/policy")
    def change_policy5(r: Request, body: Policy):
        u = actor(r, True)
        c = r.state.c
        lock(c, "schedule/" + u.org)
        old = policy(c, u.org)
        q(
            c,
            "INSERT INTO queue_policy(org,actor,previous,settings) VALUES(:o,:a,CAST(:p AS jsonb),CAST(:v AS jsonb))",
            o=u.org,
            a=u.id,
            p=old.model_dump_json(),
            v=body.model_dump_json(),
        )
        event(c, u.id, "task.policy.set", u.org, r.state.trace)
        return body

    @api.get("/policy/history")
    def policies5(r: Request):
        u = actor(r, True)
        event(r.state.c, u.id, "task.policy.history", u.org, r.state.trace)
        return q(
            r.state.c,
            "SELECT * FROM queue_policy WHERE org=:o ORDER BY id DESC",
            o=u.org,
        ).all()
