"""Short, fenced transfers. No database handle leaves the API process."""

from uuid import UUID
import base64, json, secrets
from typing import Literal
from fastapi import Request
from pydantic import Field
from wamith_data.storage import lock, Store
from .directory import Change
from . import limits
from .providers import root
from .core import query as q, event, sha, setting
from .tasks import attempt, row_for, allowed, checked, log, canonical


class Lease(Change):
    task: UUID
    unit: UUID
    generation: int = Field(gt=0)


class Commit(Lease):
    output: dict
    digest: str = Field(pattern="^[a-f0-9]{64}$")


class Fault(Lease):
    code: Literal["input", "processing", "timeout", "resource"]


def identity(r):
    name = r.headers.get("x-worker", "")
    path = root() / "workers.json"
    if (
        not path.is_file()
        or r.cookies
        or path.is_symlink()
        or path.stat().st_mode & 0o077
    ):
        raise PermissionError()
    item = json.loads(path.read_text()).get(name)
    bearer = r.headers.get("authorization", "")
    if (
        not item
        or not bearer.startswith("Bearer ")
        or not secrets.compare_digest(sha(bearer[7:]), item["digest"])
    ):
        raise PermissionError()
    return name, item["queues"]


def transition(c, row, state, reason, trace):
    terminal = state not in ("waiting", "running")
    q(
        c,
        "UPDATE task SET state=:s,reason=:r,updated=clock_timestamp() WHERE id=:k",
        s=state,
        r=reason,
        k=row.id,
    )
    q(
        c,
        """UPDATE task_attempt SET state=:s,reason=:r,
 finished=CASE WHEN :terminal THEN clock_timestamp() END WHERE task=:k AND ordinal=:n""",
        s=state,
        r=reason,
        k=row.id,
        n=row.attempt,
        terminal=terminal,
    )
    if row.legacy:
        mapped = {"waiting": "pending", "partial": "paused", "held": "paused"}.get(
            state, state
        )
        q(c, "UPDATE job SET state=:s WHERE id=:k", s=mapped, k=row.id)
        q(
            c,
            "UPDATE attempt SET state=:s WHERE job=:k AND ordinal=:n",
            s=mapped,
            k=row.id,
            n=row.attempt,
        )
    if terminal:
        q(c, "UPDATE task SET reserved=0 WHERE id=:k", k=row.id)
    if row.state != state:
        log(c, row, state, trace)
        from .updates import announce

        if reason not in ("resume", "recovery", "retry"):
            announce(c, row, state)


def stop(c, row, trace):
    if row.state not in ("complete", "cancelled", "failed"):
        q(
            c,
            "UPDATE task_unit SET state='cancelled',lease_until=NULL WHERE task=:k AND state<>'complete'",
            k=row.id,
        )
        if row.legacy:
            q(
                c,
                "UPDATE job_page SET state='pending' WHERE job=:k AND state='running'",
                k=row.id,
            )
        transition(c, row, "cancelled", "owner", trace)
    return row_for(c, row.id).state


def text_input(c, row, page):
    if row.settings.get("text_source") == "ocr":
        unit = q(
            c,
            """SELECT n.* FROM task_unit n JOIN task t ON n.task=t.id
        WHERE t.id=:k AND t.document=:d AND t.org=:o AND t.owner=:a AND t.kind='read'
        AND t.settings->>'document_version'=:version AND n.state='complete' AND n.page=:p
        AND n.id=:i AND n.digest=:h AND n.number=:n AND n.attempt=:attempt""",
            k=row.settings["source_task"],
            d=row.document,
            o=row.org,
            a=row.owner,
            version=row.settings["document_version"],
            p=page["id"],
            i=page["unit"],
            h=page["digest"],
            n=page["number"],
            attempt=page["attempt"],
        ).first()
        if not unit:
            raise ValueError("missing committed source")
        v = json.loads(result_file(c, row, unit))["page"]
        if (
            v["source"]["sha256"] != page["image"]
            or v["reader"]["sha256"] != row.settings["model_digest"]
        ):
            raise ValueError("source mismatch")
        return v["text"]
    if page["revision"]:
        record = q(
            c,
            "SELECT body,provenance FROM revision WHERE document=:d AND page=:p AND id=:i",
            d=row.document,
            p=page["id"],
            i=page["revision"],
        ).one()
        if record.provenance == "legacy-selected":
            lines = record.body["lines"]
            order = record.body["order"]
            if sorted(order) != list(range(len(lines))):
                raise ValueError("order")
            return "\n".join(lines[i] for i in order)
        return record.body["text"]
    lines = q(
        c,
        """SELECT f.text FROM first_reading f JOIN line l ON f.line=l.id JOIN region r ON r.id=l.region
 WHERE r.page=:p AND r.document=:d ORDER BY r.position,l.position""",
        p=page["id"],
        d=row.document,
    ).all()
    if row.settings.get("text_source") == "original" and not lines:
        raise ValueError("missing original")
    return "\n".join(x.text for x in lines)


def result_file(c, row, unit):
    return Store().read(
        q(
            c,
            "SELECT * FROM artifact WHERE id=:i AND owner=:a AND org=:o AND digest=:h AND bucket='results'",
            i=unit.result,
            a=row.owner,
            o=row.org,
            h=unit.digest,
        ).one()
    )


def source(c, row, unit):
    if row.kind == "read":
        obj = q(
            c,
            """SELECT a.* FROM artifact a JOIN page p ON p.image=a.id
    WHERE p.id=:p AND p.document=:d AND a.owner=:a AND a.org=:o AND a.bucket='pages' AND a.digest=:h AND a.id=:i""",
            p=unit.page,
            d=row.document,
            a=row.owner,
            o=row.org,
            h=unit.seed["digest"],
            i=unit.seed["source"],
        ).one()
        return dict(
            image=base64.b64encode(Store().read(obj)).decode(), digest=obj.digest
        )
    if row.kind == "training":
        prev = q(
            c,
            "SELECT * FROM task_unit WHERE task=:k AND position=:p AND state='complete'",
            k=row.id,
            p=unit.position - 1,
        ).first()
        return dict(
            step=unit.number,
            checkpoint=json.loads(result_file(c, row, prev))["checkpoint"]
            if prev
            else 0.0,
        )
    if not q(
        c,
        """SELECT 1 FROM document d JOIN artifact a ON a.id=d.original
        WHERE d.id=:d AND a.digest=:digest""",
        d=row.document,
        digest=row.settings["document_version"],
    ).first():
        raise ValueError("document changed")
    return dict(
        pages=[
            dict(number=p["number"], text=text_input(c, row, p))
            for p in unit.seed["pages"]
        ]
    )


def restart_remaining(c, row, trace, action, number=None):
    remaining = (
        q(
            c,
            "SELECT count(*) AS n FROM task_unit WHERE task=:k AND state<>'complete'",
            k=row.id,
        )
        .one()
        .n
    )
    if not remaining:
        return 0
    if row.state in ("cancelled", "failed") and action != "retry":
        raise ValueError("explicit retry required")
    if action == "retry" and row.state not in (
        "partial",
        "cancelled",
        "failed",
        "held",
        "waiting",
        "running",
    ):
        raise ValueError("state")
    if (
        number is not None
        and not q(
            c,
            "SELECT id FROM task_unit WHERE task=:k AND number=:n AND state='failed'",
            k=row.id,
            n=number,
        ).first()
    ):
        raise ValueError("failed page required")
    if row.state in ("waiting", "running"):
        # A healthy running lease belongs to its current generation.
        if (
            q(
                c,
                "SELECT id FROM task_unit WHERE task=:k AND state='leased' AND lease_until>clock_timestamp()",
                k=row.id,
            ).first()
            or row.state == "waiting"
        ):
            return remaining
        transition(c, row, "partial", action, trace)
    if action == "recovery":
        single = q(
            c,
            """SELECT u.number FROM task_event e JOIN task_unit u ON u.id=e.unit
         WHERE e.task=:k AND e.attempt=:n AND e.code='single'""",
            k=row.id,
            n=row.attempt,
        ).first()
        if single:
            number = single.number
    previous = (
        q(
            c,
            "SELECT id FROM task_attempt WHERE task=:k AND ordinal=:n",
            k=row.id,
            n=row.attempt,
        )
        .one()
        .id
    )
    q(
        c,
        """UPDATE task_unit SET state='pending',worker=NULL,error=NULL,lease_until=NULL,heartbeat=NULL
      WHERE task=:k AND state<>'complete'""",
        k=row.id,
    )
    if row.legacy:
        q(
            c,
            "UPDATE job_page SET state='pending' WHERE job=:k AND state<>'complete'",
            k=row.id,
        )
    row = q(
        c, "UPDATE task SET attempt=attempt+1 WHERE id=:k RETURNING *", k=row.id
    ).one()
    limits.reserve(c, row, 1 if number else remaining)
    attempt(c, row, previous)
    transition(c, row, "waiting", action, trace)
    log(c, row, action, trace)
    if number:
        target = q(
            c, "SELECT * FROM task_unit WHERE task=:k AND number=:n", k=row.id, n=number
        ).one()
        log(c, row, "single", trace, target)
        return 1
    return remaining


def recover(c, org, trace):
    expired = q(
        c,
        """SELECT t.* FROM task t JOIN task_unit n ON n.task=t.id WHERE t.org=:o AND t.state='running' AND n.state='leased'
    AND n.lease_until<=clock_timestamp() ORDER BY t.id LIMIT 32 FOR UPDATE OF t SKIP LOCKED""",
        o=org,
    ).all()
    for row in expired:
        # Re-read after locking, in case a concurrent heartbeat already won.
        lease = q(
            c,
            "SELECT * FROM task_unit WHERE task=:k AND state='leased' AND lease_until<=clock_timestamp()",
            k=row.id,
        ).first()
        if lease:
            log(c, row, "expired", trace, lease)
            restart_remaining(c, row, trace, "recovery")


def claim(c, name, queues, org, trace):
    lock(c, "schedule/" + org)
    recover(c, org, trace)
    if q(
        c, "SELECT id FROM task_unit WHERE worker=:w AND state='leased' LIMIT 1", w=name
    ).first():
        return None
    row = limits.choose(c, org, queues)
    if not row:
        return None
    try:
        allowed(c, row)
    except PermissionError:
        transition(c, row, "held", "permissions", trace)
        return None
    budget = limits.balance(c, row.org, row.owner)
    if budget["used"] + budget["reserved"] > budget["limit"]:
        transition(c, row, "held", "capacity", trace)
        return None
    unit = q(
        c,
        """UPDATE task_unit SET state='leased',generation=generation+1,worker=:w,acquired=clock_timestamp(),
 heartbeat=clock_timestamp(),lease_until=clock_timestamp()+interval '30 seconds',
 attempt=(SELECT id FROM task_attempt WHERE task=:k AND ordinal=:n)
 WHERE id=(SELECT id FROM task_unit WHERE task=:k AND state='pending' ORDER BY CASE WHEN id=(SELECT unit FROM task_event WHERE task=:k AND attempt=:n AND code='single') THEN 0 ELSE 1 END,position LIMIT 1) RETURNING *""",
        w=name,
        k=row.id,
        n=row.attempt,
    ).one()
    if row.legacy:
        q(c, "UPDATE job_page SET state='running' WHERE id=:i", i=unit.id)
    transition(c, row, "running", "processing", trace)
    log(c, row, "leased", trace, unit)
    q(c, "UPDATE processor SET current_unit=:u WHERE name=:w", u=unit.id, w=name)
    try:
        payload = source(c, row, unit)
    except (ValueError, TypeError, KeyError, OSError, LookupError):
        fail(c, row, unit, "input", trace)
        return None
    return dict(
        lease=dict(task=row.id, unit=unit.id, generation=unit.generation),
        attempt=unit.attempt,
        number=unit.number,
        kind=row.kind,
        settings=row.settings,
        journey=row.journey,
        payload=payload,
    )


def fence(c, body, name, queues, org, trace):
    row = row_for(c, str(body.task), True)
    if not row or row.org != org or row.kind not in queues:
        raise PermissionError()
    unit = q(
        c,
        "SELECT *,lease_until>clock_timestamp() AS valid FROM task_unit WHERE task=:k AND id=:u",
        k=row.id,
        u=str(body.unit),
    ).first()
    if not unit or unit.worker != name:
        raise PermissionError()
    if unit.generation != body.generation:
        raise ValueError("stale generation")
    if (
        unit.state == "complete"
        and isinstance(body, Commit)
        and unit.digest == body.digest
        and sha(canonical(body.output)) == unit.digest
    ):
        allowed(c, row)
        return row, None
    if row.state != "running" or unit.state != "leased" or not unit.valid:
        raise ValueError("expired")
    allowed(c, row)
    return row, unit


def fail(c, row, unit, code, trace):
    q(
        c,
        "UPDATE task_unit SET state='failed',error=:e,lease_until=NULL WHERE id=:u",
        u=unit.id,
        e=code,
    )
    if row.legacy:
        q(c, "UPDATE job_page SET state='failed' WHERE id=:u", u=unit.id)
    log(c, row, code, trace, unit)
    done = (
        q(
            c,
            "SELECT FROM task_unit WHERE task=:k AND state='complete' LIMIT 1",
            k=row.id,
        ).first()
        is not None
    )
    transition(c, row, "partial" if done else "failed", code, trace)


def validate(row, unit, output):
    if output.get("kind") != row.kind or output.get("number") != unit.number:
        return False
    if row.kind == "read":
        page = output.get("page", {})
        if (
            not isinstance(page, dict)
            or page.get("contract") != "wamith.page/1"
            or page.get("source", {}).get("sha256") != unit.seed["digest"]
            or (page.get("reader") or {}).get("sha256") != row.settings["model_digest"]
        ):
            return False
        return (
            isinstance(page.get("text"), str)
            and isinstance(page.get("lines"), list)
            and all(
                x.get("sequence") == i + 1 and len(x.get("box", [])) == 4
                for i, x in enumerate(page["lines"])
            )
        )
    if row.kind == "export":
        return isinstance(output.get("text"), str)
    if row.kind == "integration":
        return [x["number"] for x in output["pages"]] == row.settings["scope"]
    return output.get("step") == unit.number and isinstance(
        output.get("checkpoint"), (int, float)
    )


def commit(c, row, unit, body, trace):
    raw = canonical(body.output)
    if (
        len(raw.encode()) > 16 * 1024**2
        or sha(raw) != body.digest
        or not validate(row, unit, body.output)
    ):
        raise ValueError("output")
    if row.kind in ("integration", "export"):
        pages = source(c, row, unit)["pages"]
        if row.kind == "export":
            matches = body.output["text"] == "\n\f\n".join(x["text"] for x in pages)
        else:
            matches = (
                body.output.get("journey") == row.journey
                and body.output["pages"] == pages
            )
        if not matches:
            raise ValueError("wrong text or journey")
    if not limits.consume(c, row, len(raw.encode()), body.digest):
        fail(c, row, unit, "capacity", trace)
        return False
    artifact = Store().save(c, row.org, row.owner, "results", raw.encode())
    q(
        c,
        """UPDATE task_unit SET state='complete',lease_until=NULL,result=:r,digest=:h,committed=clock_timestamp() WHERE id=:u""",
        u=unit.id,
        r=artifact,
        h=body.digest,
    )
    if row.legacy:
        q(
            c,
            "UPDATE job_page SET state='complete',result=:r WHERE id=:u",
            u=unit.id,
            r=artifact,
        )
    limits.warn(c, row.org, row.owner)
    log(c, row, "published", trace, unit)
    if (
        q(
            c,
            "SELECT id FROM task_unit WHERE task=:k AND state<>'complete' LIMIT 1",
            k=row.id,
        ).first()
        is None
    ):
        transition(c, row, "complete", "done", trace)
    elif q(
        c,
        "SELECT id FROM task_event WHERE task=:k AND attempt=:n AND unit=:i AND code='single'",
        k=row.id,
        n=row.attempt,
        i=unit.id,
    ).first():
        transition(c, row, "partial", "pending", trace)
    return True


def register(api, actor):
    def worker(r, action):
        c = r.state.c
        name, queues = identity(r)
        from .health import observe

        observe(r, name)
        org = setting(c).org
        event(c, None, "task.worker." + action, name, r.state.trace)
        q(
            c,
            """INSERT INTO processor(name,org,queues) VALUES(:w,:o,:qs)
    ON CONFLICT(name) DO UPDATE SET seen=clock_timestamp(),queues=excluded.queues,current_unit=NULL""",
            w=name,
            o=org,
            qs=queues,
        )
        return c, name, queues, org, r.state.trace

    @api.post("/work/claim")
    def pull(r: Request):
        """Worker only. Acquire one scoped input and an expiring generation."""
        return claim(*worker(r, "claim"))

    @api.post("/work/beat")
    def heartbeat(r: Request, body: Lease):
        c, *args = worker(r, "beat")
        row, unit = fence(c, body, *args)
        q(
            c,
            "UPDATE task_unit SET heartbeat=clock_timestamp(),lease_until=clock_timestamp()+interval '30 seconds' WHERE id=:i",
            i=unit.id,
        )
        q(
            c,
            "UPDATE processor SET current_unit=:i WHERE name=:w",
            i=unit.id,
            w=unit.worker,
        )
        return {"valid": True}

    @api.post("/work/commit")
    def publish(r: Request, body: Commit):
        c, *args = worker(r, "commit")
        row, unit = fence(c, body, *args)
        if unit:
            if not commit(c, row, unit, body, r.state.trace):
                return {"published": False, "duplicate": False}
        return {"published": True, "duplicate": unit is None}

    @api.post("/work/fail")
    def failed(r: Request, body: Fault):
        c, *args = worker(r, "fail")
        row, unit = fence(c, body, *args)
        fail(c, row, unit, body.code, r.state.trace)
        return {"stopped": True}

    @api.post("/tasks/{key}/cancel")
    def cancel(r: Request, key: UUID):
        """Acknowledge after the task lock has fenced all outstanding deliveries."""
        u = actor(r)
        c = r.state.c
        row = checked(c, u, str(key), write=True)
        event(c, u.id, "task.cancel", row.id, r.state.trace)
        return {"state": stop(c, row, r.state.trace)}

    def again(r, key, action, number=None):
        c = r.state.c
        user = actor(r)
        row = checked(c, user, str(key), write=True)
        allowed(c, row)
        event(c, user.id, "task." + action, row.id, r.state.trace)
        n = restart_remaining(c, row, r.state.trace, action, number)
        return dict(id=row.id, remaining=n, attempt=row_for(c, row.id).attempt)

    @api.post("/tasks/{key}/resume")
    def resume(r: Request, key: UUID):
        """Resume missing work on the pinned document only. Complete jobs are a no-op."""
        return again(r, key, "resume")

    @api.post("/tasks/{key}/retry")
    def retry(r: Request, key: UUID, number: int | None = None):
        """Explicit retry. A supplied page must be the failed page of this attempt."""
        return again(r, key, "retry", number)
