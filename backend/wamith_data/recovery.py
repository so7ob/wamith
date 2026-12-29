"""Durable page work for local workers. Corrections never share a result slot."""

from sqlalchemy import func, select, text

from . import schema as t
from .library import access, put


def resume(c, store, actor, job_id, process, limit=None):
    job = c.execute(select(t.job).where(t.job.c.id == job_id).with_for_update()).one()
    if c.scalar(text("SELECT to_regclass('task') IS NOT NULL")) and c.scalar(
        text("SELECT EXISTS(SELECT FROM task WHERE legacy=:j)"), {"j": job_id}
    ):
        raise ValueError("Use the durable task dispatcher")
    doc = access(c, actor, job.document, edit=True)
    if job.state == "cancelled":
        raise ValueError("cancelled")
    work = c.execute(
        select(t.unit, t.page.c.number)
        .join(t.page, t.unit.c.page == t.page.c.id)
        .where(t.unit.c.job == job.id)
        .order_by(t.page.c.number)
        .with_for_update()
    ).all()
    remaining = [r for r in work if r.state != "complete"]
    if not work:
        raise ValueError("empty job")
    if not remaining:
        return []
    if limit is not None and limit < 1:
        raise ValueError("positive limit required")
    attempt = (
        c.scalar(select(func.max(t.attempt.c.ordinal)).where(t.attempt.c.job == job.id))
        or 0
    )
    selected = remaining[:limit]
    state = "complete" if len(selected) == len(remaining) else "paused"
    for row in selected:
        data = process(row.number, job.model)
        if not data:
            raise ValueError("empty result")
        result = store.save(c, doc.org, actor, "results", data)
        c.execute(
            t.unit.update()
            .where(t.unit.c.id == row.id)
            .values(state="complete", result=result)
        )
    put(
        c,
        t.attempt,
        org=job.org,
        document=doc.id,
        job=job.id,
        ordinal=attempt + 1,
        state=state,
    )
    c.execute(t.job.update().where(t.job.c.id == job.id).values(state=state))
    return [r.number for r in selected]


def results(c, store, actor, job, reason=""):
    record = c.execute(select(t.job).where(t.job.c.id == job)).one()
    doc = access(c, actor, record.document, reason=reason)
    rows = c.execute(
        select(t.artifact, t.page.c.number)
        .select_from(t.unit)
        .join(t.page, t.unit.c.page == t.page.c.id)
        .join(t.artifact, t.unit.c.result == t.artifact.c.id)
        .where(
            t.unit.c.job == job,
            t.unit.c.state == "complete",
            t.artifact.c.owner.is_not_distinct_from(doc.owner),
            t.artifact.c.org == doc.org,
            t.artifact.c.bucket == "results",
            t.unit.c.document == doc.id,
        )
    )
    return {r.number: store.read(r) for r in rows}
