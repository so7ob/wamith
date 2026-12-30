"""Per-principal notifications and an explicit allowlist for processing diagnostics."""

import os, shutil
from typing import Literal
from fastapi import Request, Query
from fastapi.responses import JSONResponse
from fastapi.encoders import jsonable_encoder
from pydantic import Field
from .core import query as q, event
from .directory import Change
from .tasks import checked


class Preferences(Change):
    complete: bool = True
    failed: bool = True
    partial: bool = True
    cancelled: bool = True
    quota: bool = True
    decisions: bool = True
    statements: bool = True
    assignments: bool = True


class Seen(Change):
    ids: list[int] = Field(min_length=1, max_length=500)


def announce(c, row, state):
    if state not in ("complete", "failed", "partial", "cancelled"):
        return
    q(
        c,
        """INSERT INTO task_notice(org,owner,task,attempt,kind)
 SELECT org,account,:t,:n,:s FROM membership WHERE account=:a AND org=:o AND coalesce((notify->>CAST(:s AS text))::boolean,true)
 ON CONFLICT(task,attempt,kind) DO NOTHING""",
        o=row.org,
        a=row.owner,
        t=row.id,
        n=row.attempt,
        s=state,
    )


def inbox(c, user, ids=None):
    items = q(
        c,
        """SELECT id,task,attempt,kind,at,seen,
 (SELECT a.id FROM task_attempt a WHERE a.task=n.task AND a.ordinal=n.attempt) AS attempt_id
 FROM task_notice n
 WHERE org=:o AND owner=:a AND (CAST(:ids AS bigint[]) IS NULL OR id=ANY(CAST(:ids AS bigint[]))) ORDER BY id DESC""",
        o=user.org,
        a=user.id,
        ids=ids,
    )
    authorized = set()
    for note in items:
        if note.task and note.task not in authorized:
            try:
                checked(c, user, note.task)
            except PermissionError:
                continue
            authorized.add(note.task)
        yield note


Level = Literal["", "info", "warning", "error"]


def operations(c, org, term, before=None, size=200, level=""):
    return q(
        c,
        """SELECT * FROM (SELECT CASE WHEN e.code IN ('failed','timeout','input','resource','capacity') THEN 'error'
 WHEN e.code IN ('expired','recovery','partial','held','cancelled') THEN 'warning' ELSE 'info' END AS level,e.id,e.at,e.task,e.attempt,e.code,e.trace,e.generation,e.worker,
 n.number,t.kind,t.journey FROM task_event e JOIN task t ON t.id=e.task
 LEFT JOIN task_unit n ON n.id=e.unit WHERE t.org=:o
 AND (CAST(:before AS bigint) IS NULL OR e.id<:before)
 AND strpos(lower(concat_ws(' ',e.task,e.trace,t.journey,t.kind,e.code,e.worker)),lower(:term))>0
 ) AS events WHERE (:level='' OR level=:level) ORDER BY id DESC LIMIT :size""",
        o=org,
        before=before,
        term=term.strip(),
        size=size,
        level=level,
    ).all()


def register(api, actor):
    def context(r, action, admin=False):
        u = actor(r, admin)
        event(
            r.state.c, u.id, "task." + action, u.org if admin else u.id, r.state.trace
        )
        return r.state.c, u

    @api.get("/notices")
    def notices(r: Request):
        c, u = context(r, "notices")
        return list(inbox(c, u))

    @api.post("/notices/read")
    def mark(r: Request, body: Seen):
        c, u = context(r, "seen")
        if {x.id for x in inbox(c, u, body.ids)} != set(body.ids):
            raise PermissionError()
        q(
            c,
            "UPDATE task_notice SET seen=true WHERE owner=:a AND id=ANY(:ids)",
            a=u.id,
            ids=body.ids,
        )
        return dict(seen=len(set(body.ids)))

    @api.get("/task-config")
    def preferences(r: Request):
        c, u = context(r, "settings")
        return Preferences(
            **(
                q(c, "SELECT notify FROM membership WHERE account=:a", a=u.id)
                .one()
                .notify
                or {}
            )
        )

    @api.post("/task-config")
    def configure(r: Request, body: Preferences):
        c, u = context(r, "settings.change")
        q(
            c,
            "UPDATE membership SET notify=CAST(:v AS jsonb) WHERE account=:a",
            a=u.id,
            v=body.model_dump_json(),
        )
        return body

    @api.get("/work/health")
    def health(r: Request):
        """Administrative view. Worker health reflects actual heartbeat age."""
        c, u = context(r, "health", True)
        from .health import snapshot

        slots = q(
            c,
            """SELECT name,seen,queues,(SELECT max(e.at) FROM task_event e JOIN task t ON t.id=e.task WHERE e.worker=name AND e.code='published' AND t.org=:o) AS last_success,seen>clock_timestamp()-interval '15 seconds' AS responding,
    (SELECT count(*) FROM task_unit n WHERE n.worker=name AND n.state='leased' AND n.lease_until>clock_timestamp()) AS busy
    FROM processor WHERE org=:o ORDER BY name""",
            o=u.org,
        ).all()
        jobs = q(
            c,
            "SELECT state,count(*) AS n FROM task WHERE org=:o GROUP BY state",
            o=u.org,
        ).all()
        return dict(
            application="FastAPI",
            database="PostgreSQL",
            workers=slots,
            services=snapshot(slots),
            counts=jobs,
            cpu=os.cpu_count(),
            free=shutil.disk_usage(os.environ["WAMITH_STORAGE"]).free,
        )

    @api.get("/operations")
    def activity(
        r: Request,
        term: str = Query("", max_length=160),
        level: Level = "",
        before: int | None = Query(None, gt=0),
    ):
        c, u = context(r, "operations", True)
        return operations(c, u.org, term, before, level=level)

    @api.get("/operations/export")
    def activity_export(
        r: Request, level: Level = "", term: str = Query("", max_length=160)
    ):
        """Fixed field allowlist. Neither document nor diagnostic messages are exported."""
        c, u = context(r, "operations.export", True)
        return JSONResponse(
            jsonable_encoder(operations(c, u.org, term, size=None, level=level)),
            headers={"Content-Disposition": "attachment; filename=operations.json"},
        )
