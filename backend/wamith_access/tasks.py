"""Versioned job ledger. A committed pending unit is its own durable dispatch."""

import json
from uuid import UUID
from typing import Literal
from fastapi import Request, Query
from pydantic import Field, model_validator
from wamith_data import schema as t
from wamith_data.library import access, put, library
from wamith_data.storage import lock, Store
from .core import query as q, sha, event
from .directory import Change
from .roles import catalog
from .routes import Reason

# Reader profile digests are public metadata. The engine rechecks the actual files at load.
READERS = {
    "baseline": "4b365feb518204c465543c94174d839234c07d3f00444d1ed9b7d963ee3b65d5",
    "v1": "4b365feb518204c465543c94174d839234c07d3f00444d1ed9b7d963ee3b65d5",
    "v1-fp32": "97d5f73dc2abf55ffe306720f4d5681636b6cf784eaaa9c8582b12cb44904ca9",
    "v1-int8": "37acb6288f5d557b0dbf16cbd864baa7aedd6cd10e630fbf8f4f2b5ce5b9f8a6",
}

Kind = Literal["read", "export", "integration", "training"]
State = Literal[
    "waiting", "running", "held", "partial", "failed", "cancelled", "complete"
]
HISTORY = {
    "waiting": ("pending", "waiting", "queued", "في الانتظار"),
    "running": ("running", "processing", "قيد المعالجة", "جارٍ التحويل"),
    "complete": ("complete", "completed", "success", "مكتملة", "اكتملت", "مستوردة"),
    "partial": ("partial", "paused", "جزئية", "متوقفة"),
    "failed": ("failed", "failure", "فشلت", "متعثرة"),
    "cancelled": ("cancelled", "canceled", "أُوقفت", "ملغاة"),
}


def historical(raw):
    return next((s for s, values in HISTORY.items() if raw in values), "unresolved")


def canonical(value):
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


class UnsupportedReader(ValueError):
    pass


class Submit(Change):
    text_source: Literal["legacy", "original", "revision", "ocr"] | None = None
    source_task: UUID | None = None
    revisions: dict[str, str] | None = Field(default=None, max_length=500)
    replaces: UUID | None = None
    failed_attempt: UUID | None = None
    source_version: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    operation: UUID
    kind: Kind
    document: str | None = Field(default=None, min_length=1, max_length=80)
    pages: list[int] = Field(default_factory=list, max_length=500)
    model: str | None = Field(default=None, min_length=1, max_length=80)
    profile: Literal["fast", "balanced", "quality"] = "quality"
    steps: int = Field(default=1, ge=1, le=100)
    priority: int = Field(default=1, ge=0, le=2)

    @model_validator(mode="after")
    def scope(self):
        if (
            (self.text_source and self.kind not in ("export", "integration"))
            or (self.text_source == "ocr") != (self.source_task is not None)
            or (self.text_source == "revision") != (self.revisions is not None)
        ):
            raise ValueError("text source")
        link = (self.replaces, self.failed_attempt, self.source_version)
        if any(link) and (not all(link) or self.kind == "training"):
            raise ValueError("incomplete source replacement")
        if (
            (self.kind == "training") != (self.document is None)
            or len(set(self.pages)) != len(self.pages)
            or any(x < 1 or x > 2147483647 for x in self.pages)
        ):
            raise ValueError("scope")
        if (
            self.kind != "read"
            and self.model
            or self.kind == "training"
            and self.pages
            or self.kind != "training"
            and self.steps != 1
        ):
            raise ValueError("type")
        return self


class Selection(Change):
    ids: list[str] = Field(min_length=1, max_length=500)
    reason: Reason | None = None


def allowed(c, row, *, execution=True):
    u = q(
        c,
        """SELECT a.* FROM account a JOIN membership m ON m.account=a.id
 WHERE a.org=:o AND a.id=:a AND m.enabled AND m.active FOR SHARE OF a,m""",
        o=row.org,
        a=row.owner,
    ).first()
    if not u or row.kind == "training" and u.role != "admin":
        raise PermissionError()
    if row.document:
        access(c, u.id, row.document, edit=True)
    if row.model and not any(x["id"] == row.model for x in catalog(c, u)):
        # A change to the default reader is not a revocation. Older jobs lack
        # the selection marker, so also consult explicit revocations.
        if (
            (execution and row.kind == "read")
            or row.settings.get("selection") == "grant"
            or (
                "selection" not in row.settings
                and q(
                    c,
                    """SELECT 1 FROM access_event WHERE org=:o AND action='revoke.models'
            AND reference=:u AND reason=:m AND at>=:created LIMIT 1""",
                    o=row.org,
                    u=row.owner,
                    m=row.model,
                    created=row.created,
                ).first()
            )
        ):
            raise PermissionError()
    return u


def log(c, row, code, trace, unit=None):
    q(
        c,
        """INSERT INTO task_event(task,attempt,code,trace,unit,generation,worker)
 VALUES(:t,:n,:code,:trace,:u,:g,:w)""",
        t=row.id,
        n=row.attempt,
        code=code,
        trace=trace,
        u=unit.id if unit else None,
        g=unit.generation if unit else None,
        w=unit.worker if unit else None,
    )


def row_for(c, key, locked=False):
    return q(
        c, "SELECT * FROM task WHERE id=:k" + (" FOR UPDATE" if locked else ""), k=key
    ).first()


def checked(c, u, key, reason=None, write=False):
    row = row_for(c, key, write)
    if (
        not row
        or row.org != u.org
        or (row.owner != u.id and (u.role != "admin" or not reason or write))
        or reason
        and u.role != "admin"
    ):
        raise PermissionError()
    allowed(c, row, execution=False)
    return row


def attempt(c, row, previous=None):
    uid = t.uid()
    q(
        c,
        "INSERT INTO task_attempt(id,task,ordinal,previous,state,reason) VALUES(:i,:t,:n,:p,'waiting','queue')",
        i=uid,
        t=row.id,
        n=row.attempt,
        p=previous,
    )
    if row.legacy:
        put(
            c,
            t.attempt,
            id=uid,
            org=row.org,
            document=row.document,
            job=row.id,
            ordinal=row.attempt,
            state="pending",
        )


def failure(c, u, key, *, locked=False):
    row = checked(c, u, key, write=locked)
    if row.owner != u.id or not row.document or row.state not in ("failed", "partial"):
        raise PermissionError()
    return row


def pin_text(c, u, body, pages, settings):
    mode = body.text_source or "legacy"
    settings["text_source"] = mode
    model = None
    units = {}
    if mode == "ocr":
        prior = checked(c, u, str(body.source_task))
        if (
            prior.owner != u.id
            or prior.document != body.document
            or prior.kind != "read"
        ):
            raise PermissionError()
        if prior.settings["document_version"] != settings["document_version"]:
            raise ValueError("document version")
        model = prior.model
        settings.update(
            source_task=prior.id,
            source_journey=prior.journey,
            model_digest=prior.settings["model_digest"],
            model_version=prior.settings["model_version"],
        )
        if "selection" in prior.settings:
            settings["selection"] = prior.settings["selection"]
        units = {
            x.page: x
            for x in q(
                c,
                "SELECT * FROM task_unit WHERE task=:k AND state='complete'",
                k=prior.id,
            )
        }
    if mode == "revision" and set(body.revisions) != {str(x.number) for x in pages}:
        raise ValueError("select each page revision")
    pinned = []
    for p in pages:
        ref = dict(id=p.id, number=p.number, revision=None)
        if mode == "ocr":
            v = units.get(p.id)
            if (
                not v
                or v.number != p.number
                or not v.digest
                or v.seed["digest"] != p.digest
            ):
                raise ValueError("unavailable page result")
            ref.update(unit=v.id, digest=v.digest, attempt=v.attempt, image=p.digest)
        elif mode == "revision":
            ref["revision"] = body.revisions[str(p.number)]
            if (
                not ref["revision"]
                or not q(
                    c,
                    "SELECT 1 FROM revision WHERE document=:d AND page=:p AND id=:i",
                    d=body.document,
                    p=p.id,
                    i=ref["revision"],
                ).first()
            ):
                raise ValueError("revision does not belong to page")
        elif mode == "legacy":
            ref["revision"] = p.revision
        pinned.append(ref)
    settings["sources"] = pinned
    return model, pinned


def create(c, u, body, trace):
    operation = str(body.operation)
    lock(c, "task/" + u.id + "/" + operation)
    request = body.model_dump(mode="json")
    # Keep the original operation fingerprint when no extension was requested.
    for field in (
        "text_source",
        "source_task",
        "revisions",
        "replaces",
        "failed_attempt",
        "source_version",
    ):
        if request[field] is None:
            del request[field]
    fingerprint = sha(canonical(request))
    existing = q(
        c, "SELECT * FROM task WHERE owner=:a AND operation=:k", a=u.id, k=operation
    ).first()
    if existing:
        if existing.fingerprint != fingerprint:
            raise ValueError("operation conflict")
        allowed(c, existing, execution=False)
        return existing
    if body.priority > 1 and u.role != "admin":
        raise PermissionError()
    key = t.uid()
    settings = dict(profile=body.profile)
    model = legacy = None
    if body.kind == "training":
        if u.role != "admin":
            raise PermissionError()
        settings["adapter"] = "linear-calibration/1"
        work = [(i + 1, None, {"step": i + 1}) for i in range(body.steps)]
    else:
        doc = access(c, u.id, body.document, edit=True)
        settings.update(
            source=doc.original,
            document_version=q(
                c,
                "SELECT digest FROM artifact WHERE id=:a AND owner=:u",
                a=doc.original,
                u=u.id,
            )
            .one()
            .digest,
        )
        if body.replaces:
            prior = failure(c, u, str(body.replaces), locked=True)
            item = q(
                c,
                "SELECT id,reason FROM task_attempt WHERE id=:id AND task=:key AND ordinal=:n AND state IN ('failed','partial')",
                id=str(body.failed_attempt),
                key=prior.id,
                n=prior.attempt,
            ).first()
            if not item or prior.kind != body.kind:
                raise PermissionError()
            if settings["document_version"] != body.source_version or (
                doc.id == prior.document
                and prior.settings["document_version"] == body.source_version
            ):
                raise ValueError("source changed or unchanged replacement")
            settings["replaces"] = dict(
                task=prior.id, attempt=item.id, reason=item.reason
            )
        pages = q(
            c,
            """SELECT p.id,p.number,p.image,a.digest,
      (SELECT id FROM revision WHERE page=p.id ORDER BY saved_at DESC NULLS LAST,id DESC LIMIT 1) AS revision
      FROM page p LEFT JOIN artifact a ON p.image=a.id AND a.owner=:u AND a.bucket='pages'
      WHERE p.document=:d AND (cardinality(CAST(:pages AS int[]))=0 OR p.number=ANY(CAST(:pages AS int[])))
      ORDER BY array_position(CAST(:pages AS int[]),p.number),p.number""",
            u=u.id,
            d=doc.id,
            pages=body.pages,
        ).all()
        if not 1 <= len(pages) <= 500 or body.pages and len(body.pages) != len(pages):
            raise ValueError("invalid scope")
        settings["scope"] = [p.number for p in pages]
        if body.kind == "read":
            entry = next(
                (
                    x
                    for x in catalog(c, u)
                    if (x["id"] == body.model if body.model else x["preferred"])
                ),
                None,
            )
            if not entry:
                raise PermissionError()
            model = entry["id"]
            binding = q(
                c,
                "SELECT a.digest,b.format FROM weight_binding b JOIN artifact a ON a.id=b.artifact WHERE b.model=:m",
                m=model,
            ).one()
            if (
                binding.format != "onnx"
                or any(not p.digest for p in pages)
                or READERS.get(entry["version"]) != binding.digest
            ):
                raise UnsupportedReader("unavailable processing resource")
            settings.update(
                model_version=entry["version"],
                model_digest=binding.digest,
                selection="default" if entry["preferred"] else "grant",
            )
            legacy = put(
                c,
                t.job,
                id=key,
                org=u.org,
                document=doc.id,
                model=model,
                state="pending",
                token="task/" + key,
            )
            work = [
                (p.number, p.id, dict(source=p.image, digest=p.digest)) for p in pages
            ]
        else:
            model, pinned = pin_text(c, u, body, pages, settings)
            work = [(1, None, dict(pages=pinned))]
    settings["digest"] = sha(canonical(settings))
    q(
        c,
        """INSERT INTO task(id,org,owner,kind,document,model,legacy,operation,fingerprint,settings,journey,priority,state)
 VALUES(:id,:o,:a,:k,:d,:m,:l,:op,:f,CAST(:s AS jsonb),:j,:p,'waiting')""",
        id=key,
        o=u.org,
        a=u.id,
        k=body.kind,
        d=body.document,
        m=model,
        l=legacy,
        op=operation,
        f=fingerprint,
        s=canonical(settings),
        j=t.uid(),
        p=body.priority,
    )
    row = row_for(c, key)
    from .limits import reserve

    reserve(c, row, len(work), new=True)
    attempt(c, row)
    for index, (number, page, seed) in enumerate(work):
        uid = t.uid()
        q(
            c,
            """INSERT INTO task_unit(id,task,position,number,page,seed)
    VALUES(:i,:t,:p,:n,:page,CAST(:s AS jsonb))""",
            i=uid,
            t=key,
            p=index,
            n=number,
            page=page,
            s=canonical(seed),
        )
        if legacy:
            put(
                c,
                t.unit,
                id=uid,
                org=u.org,
                document=doc.id,
                job=key,
                page=page,
                state="pending",
            )
    log(c, row, "accepted", trace)
    return row


def brief(c, row):
    stats = q(
        c,
        """SELECT count(*) AS total,count(*) FILTER (WHERE state='complete') AS done,
 count(*) FILTER (WHERE state='failed') AS failed,max(worker) FILTER (WHERE state='leased') AS worker
 FROM task_unit WHERE task=:k""",
        k=row.id,
    ).one()
    labels = q(
        c,
        """SELECT a.label,coalesce(d.title,'') AS title FROM account a LEFT JOIN document d ON d.id=:d WHERE a.id=:a""",
        d=row.document,
        a=row.owner,
    ).one()
    return {
        **{
            k: v
            for k, v in row.items()
            if k not in ("operation", "fingerprint", "legacy")
        },
        **stats,
        **labels,
    }


def details(c, row, after=0, attempt_id=None, notice=None):
    out = brief(c, row)
    try:
        allowed(c, row)
        out["executable"] = True
    except PermissionError:
        out["executable"] = False
    out["units"] = q(
        c,
        "SELECT id,number,page,state,generation,worker,heartbeat,lease_until,acquired,committed,digest,attempt,error FROM task_unit WHERE task=:k ORDER BY position",
        k=row.id,
    ).all()
    out["attempts"] = q(
        c, "SELECT * FROM task_attempt WHERE task=:k ORDER BY ordinal", k=row.id
    ).all()
    out["events"] = q(
        c,
        "SELECT * FROM task_event WHERE task=:k AND id>:n ORDER BY id",
        k=row.id,
        n=after,
    ).all()
    target = out["attempts"][-1]
    if notice is not None:
        origin = q(
            c,
            """SELECT a.id FROM task_notice n LEFT JOIN task_attempt a
        ON a.task=n.task AND a.ordinal=n.attempt
        WHERE n.id=:i AND n.org=:o AND n.owner=:u AND n.task=:t""",
            i=notice,
            o=row.org,
            u=row.owner,
            t=row.id,
        ).first()
        if not origin or attempt_id and origin.id != attempt_id:
            raise PermissionError()
        attempt_id = origin.id
        target = None
    if attempt_id:
        target = next((a for a in out["attempts"] if a.id == attempt_id), None)
        if not target:
            raise PermissionError()
    out["context"] = dict(
        task=row.id,
        attempt=target.id if target else None,
        ordinal=target.ordinal if target else None,
        notice=notice,
        journey=row.journey,
        document=row.document,
    )
    return out


def list_tasks(c, u, reason, term, kind, state, sort, desc, offset, limit):
    if reason and u.role != "admin":
        raise PermissionError()
    # The sort expression is selected from constants. Filtering, group totals
    # and the page share a single PostgreSQL statement and visibility snapshot.
    order = {
        k: k for k in ("created", "title", "state", "total", "priority", "updated")
    }
    order["progress"] = "done::numeric/nullif(total,0)"
    direction = "DESC" if desc else "ASC"
    records = q(
        c,
        f"""
    WITH visible AS MATERIALIZED (
      SELECT t.id,t.state,d.title,a.label
      FROM task t
      JOIN account a ON a.org=t.org AND a.id=t.owner
      JOIN membership m ON m.org=a.org AND m.account=a.id AND m.enabled AND m.active
      LEFT JOIN document d ON d.org=t.org AND d.id=t.document AND d.owner=t.owner
      WHERE t.org=:o AND (:all OR t.owner=:u) AND (:kind='' OR t.kind=:kind)
        AND (t.kind<>'training' OR a.role='admin')
        AND (t.document IS NULL OR (NOT d.deleted AND NOT EXISTS(
          SELECT FROM reconciliation r WHERE r.source=d.source AND jsonb_exists(r.evidence,'page_hold'))))
        AND (t.model IS NULL OR t.settings->>'selection'='default' OR a.role='admin'
          OR EXISTS(SELECT FROM model_default b WHERE b.org=t.org AND b.usage='reader' AND b.model=t.model)
          OR (a.role='premium' AND EXISTS(SELECT FROM model_grant g WHERE g.account=t.owner AND g.model=t.model))
          OR (NOT jsonb_exists(t.settings,'selection') AND NOT EXISTS(
           SELECT FROM access_event x WHERE x.org=t.org AND x.action='revoke.models'
           AND x.reference=t.owner AND x.reason=t.model AND x.at>=t.created)))
        AND (:term='' OR strpos(lower(concat_ws(' ',t.id,t.journey,d.title,a.label,t.kind,t.state)),lower(:term))>0)
    ), totals AS (
      SELECT jsonb_object_agg(state,n) AS counts FROM
        (SELECT state,count(*) AS n FROM visible GROUP BY state) g
    ), selected AS (
      SELECT t.*,coalesce(v.title,'') AS title,v.label,s.*
      FROM visible v JOIN task t ON t.id=v.id
      CROSS JOIN LATERAL (SELECT count(*) AS total,
        count(*) FILTER(WHERE state='complete') AS done,
        count(*) FILTER(WHERE state='failed') AS failed,
        max(worker) FILTER(WHERE state='leased') AS worker FROM task_unit WHERE task=t.id) s
      WHERE :state='' OR v.state=:state
    ), page AS (
      SELECT *,row_number() OVER (ORDER BY {order[sort]} {direction},id {direction}) AS seq
      FROM selected ORDER BY seq OFFSET :skip LIMIT :size
    )
    SELECT totals.counts,page.* FROM totals LEFT JOIN page ON TRUE ORDER BY seq""",
        o=u.org,
        u=u.id,
        all=bool(reason),
        kind=kind or "",
        term=term.strip(),
        state=state or "",
        skip=offset,
        size=limit,
    ).all()
    counts = {s: 0 for s in State.__args__}
    counts.update(records[0].counts or {})
    items = [
        {
            k: v
            for k, v in row.items()
            if k not in {"counts", "seq", "fingerprint", "operation", "legacy"}
        }
        for row in records
        if row.id
    ]
    return dict(
        counts=counts,
        total=counts[state] if state else sum(counts.values()),
        items=items,
    )


def register(api, actor):
    def context(r, action, key="tasks", reason=None):
        u = actor(r)
        event(
            r.state.c, u.id, "task." + action, key, r.state.trace, reason=reason or ""
        )
        return r.state.c, u

    @api.post("/tasks")
    def submit(r: Request, body: Submit):
        """One operation UUID per intended job. Repeating it returns the pinned job."""
        c, u = context(r, "create")
        row = create(c, u, body, r.state.trace)
        return dict(id=row.id, journey=row.journey)

    @api.get("/tasks")
    def tasks(
        r: Request,
        reason: Reason | None = None,
        q: str = Query("", max_length=160),
        kind: Kind | None = None,
        state: State | None = None,
        sort: Literal[
            "created", "title", "state", "total", "priority", "progress", "updated"
        ] = "created",
        desc: bool = True,
        offset: int = Query(0, ge=0),
        limit: int = Query(20, ge=1, le=100),
    ):
        """Personal list by default. Administrative inspection requires a purpose."""
        c, u = context(r, "list", reason=reason)
        return list_tasks(c, u, reason, q, kind, state, sort, desc, offset, limit)

    @api.get("/tasks/history")
    def history(r: Request):
        """Historical jobs are read-only and never become pending work implicitly."""
        c, u = context(r, "history")
        return [
            dict(
                id=x.id,
                document=x.document,
                raw=x.state,
                state=historical(x.state),
                source=x.source,
            )
            for x in q(
                c,
                """SELECT j.id,j.document,j.state,'job' AS source FROM job j
    JOIN document d ON d.id=j.document WHERE d.org=:o AND d.owner=:a AND NOT d.deleted AND NOT EXISTS(SELECT FROM task t WHERE t.legacy=j.id)
    UNION ALL SELECT id,document,status,'api_request' FROM api_request WHERE org=:o AND owner=:a""",
                o=u.org,
                a=u.id,
            )
        ]

    @api.post("/tasks/export")
    def export_tasks(r: Request, body: Selection):
        """All selected records must be authorized, even across pages."""
        c, u = context(r, "export", reason=body.reason)
        return [
            brief(c, checked(c, u, key, body.reason)) for key in dict.fromkeys(body.ids)
        ]

    @api.get("/tasks/text-sources/{document}")
    def text_sources(r: Request, document: str):
        """Authorized committed units and saved revisions only. Drafts are never sources."""
        c, u = context(r, "text-sources", document)
        doc = access(c, u.id, document, edit=True)
        tasks = []
        for row in q(
            c,
            """SELECT t.*,array_agg(n.number ORDER BY n.position) AS numbers FROM task t
        JOIN task_unit n ON n.task=t.id AND n.state='complete'
        JOIN artifact a ON a.id=:source AND a.digest=t.settings->>'document_version'
        WHERE t.owner=:a AND t.org=:o AND t.document=:d AND t.kind='read'
        GROUP BY t.id ORDER BY t.created DESC,t.id""",
            source=doc.original,
            a=u.id,
            o=u.org,
            d=doc.id,
        ):
            try:
                allowed(c, row, execution=False)
            except PermissionError:
                continue
            tasks.append(
                dict(id=row.id, pages=row.numbers, state=row.state, created=row.created)
            )
        versions = q(
            c,
            """SELECT p.number,v.id,v.saved_at FROM page p LEFT JOIN revision v ON v.page=p.id AND v.document=p.document
            WHERE p.document=:d ORDER BY p.number,v.saved_at DESC NULLS LAST,v.id""",
            d=doc.id,
        ).all()
        return dict(tasks=tasks, versions=versions)

    @api.get("/tasks/{key}/sources")
    def alternatives(r: Request, key: UUID):
        """Existing, available sources belonging to the owner of a failed job."""
        c, u = context(r, "alternatives", str(key))
        row = failure(c, u, str(key))
        return dict(
            items=q(
                c,
                """SELECT d.id,d.title,a.digest AS version,count(*) AS pages
            FROM document d JOIN artifact a ON a.id=d.original AND a.owner=d.owner
            JOIN page p ON p.document=d.id
            LEFT JOIN artifact i ON i.id=p.image AND i.owner=d.owner AND i.bucket='pages'
            WHERE d.owner=:u AND d.org=:o AND NOT d.deleted AND d.id=ANY(CAST(:ids AS text[]))
            AND (d.id<>:old OR a.digest<>:version)
            GROUP BY d.id,a.digest HAVING :kind<>'read' OR count(i.id)=count(*) ORDER BY d.title,d.id""",
                u=u.id,
                o=u.org,
                ids=[d.id for d in library(c, u.id)],
                old=row.document,
                version=row.settings["document_version"],
                kind=row.kind,
            ).all()
        )

    @api.get("/tasks/{key}")
    def task(
        r: Request,
        key: UUID,
        reason: Reason | None = None,
        after: int = Query(0, ge=0),
        attempt: UUID | None = None,
        notice: int | None = Query(None, gt=0),
    ):
        """Authoritative progress, page or step states, attempts and ordered events after a cursor."""
        c, u = context(r, "view", str(key), reason)
        row = checked(c, u, str(key), reason)
        if notice and u.id != row.owner:
            raise PermissionError()
        return details(c, row, after, str(attempt) if attempt else None, notice)

    @api.get("/tasks/{key}/results/{unit}")
    def result(r: Request, key: UUID, unit: UUID, reason: Reason | None = None):
        """Recheck ownership and model access. Only committed results are readable."""
        c, u = context(r, "result", str(key), reason)
        row = checked(c, u, str(key), reason)
        item = q(
            c,
            """SELECT a.* FROM task_unit n JOIN artifact a ON n.result=a.id AND n.digest=a.digest
    WHERE n.task=:k AND n.id=:id AND n.state='complete' AND a.org=:o AND a.owner=:a AND a.bucket='results'""",
            k=row.id,
            id=str(unit),
            o=row.org,
            a=row.owner,
        ).first()
        if not item:
            raise PermissionError()
        return json.loads(Store().read(item))
