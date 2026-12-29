"""Version 1 HTTP contracts for the connected library."""

from uuid import UUID
from typing import Literal
from fastapi import Request, Response, Query
from fastapi.responses import JSONResponse
from fastapi.encoders import jsonable_encoder
from pydantic import Field, BaseModel, ConfigDict
from .books import Library

Reason = Literal["support", "quality", "incident"]


class Version(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=100000)
    operation: UUID
    parent: str | None = Field(default=None, min_length=1, max_length=80)


class Batch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    keys: list[str] = Field(min_length=1, max_length=100)
    deleted: bool


def attachment(data):
    return Response(
        data,
        media_type="application/octet-stream",
        headers={"Content-Disposition": "attachment; filename=wamith.bin"},
    )


def register(api, actor):
    def service(r):
        return Library(r.state.c, actor(r), r.state.trace)

    @api.get("/books")
    def books(r: Request, q: str = Query("", max_length=120), deleted: bool = False):
        """Personal library and count for the current session."""
        return service(r).search(q, deleted)

    @api.get("/inspection")
    def inspect(
        r: Request,
        reason: Reason,
        q: str = Query("", max_length=120),
        deleted: bool = False,
    ):
        """Administrative view. A purpose is mandatory and logged."""
        return service(r).search(q, deleted, reason)

    @api.get("/audit")
    def audit(
        r: Request,
        q: str = Query("", max_length=160),
        outcome: Literal["","ok","denied"]="",
        before: int | None = Query(None, gt=0, le=9223372036854775807),
    ):
        """Search the organization history, newest first, up to 300 events before an exclusive cursor."""
        return service(r).audit_trail(q, before, outcome)

    @api.get("/audit/export")
    def export_audit(r: Request, outcome: Literal["","ok","denied"]="", q: str = Query("", max_length=160)):
        """Administrator only. Export all matches with pseudonymous actors and references, omitting reasons."""
        return JSONResponse(
            jsonable_encoder(service(r).audit_export(q,outcome)),
            headers={"Content-Disposition": "attachment; filename=wamith-audit.json"},
        )

    @api.post("/trash")
    def change_trash(r: Request, body: Batch):
        """Authorize each document and apply atomically for the owner."""
        return service(r).trash(body.keys, body.deleted)

    @api.get("/books/{key}")
    def details(r: Request, key: str, reason: Reason | None = None):
        return service(r).details(key, reason or "")

    @api.get("/books/{key}/original", response_class=Response)
    def original(r: Request, key: str, reason: Reason | None = None):
        return attachment(service(r).original(key, reason or ""))

    @api.get("/books/{key}/pages/{page}")
    def page(r: Request, key: str, page: str, reason: Reason | None = None):
        """Reading, measured confidence, geometry, corrections and immutable versions."""
        return service(r).page(key, page, reason or "")

    @api.get("/books/{key}/pages/{page}/compare")
    def compare(r: Request, key: str, page: str, reason: Reason | None = None):
        return service(r).compare(key, page, reason or "")

    @api.post("/books/{key}/pages/{page}/versions")
    def save(r: Request, key: str, page: str, body: Version):
        """Append a page version idempotently. An operation ID cannot be reused with other content."""
        return {
            "id": service(r).save(
                key, page, {"text": body.text}, str(body.operation), body.parent
            )
        }

    @api.get("/books/{key}/related")
    def related(r: Request, key: str, reason: Reason | None = None):
        """Drafts, task references and attachment references for this document."""
        return service(r).related(key, reason or "")

    @api.get("/books/{key}/jobs/{job}")
    def results(r: Request, key: str, job: str, reason: Reason | None = None):
        return service(r).results(key, job, reason or "")

    @api.get("/books/{key}/media/{kind}/{child}", response_class=Response)
    def media(
        r: Request,
        key: str,
        kind: Literal["attachment", "image", "thumbnail"],
        child: str,
        reason: Reason | None = None,
    ):
        return attachment(service(r).media(key, child, kind, reason or ""))

    @api.get("/books/{key}/export/{version}")
    def export(r: Request, key: str, version: str, reason: Reason | None = None):
        return JSONResponse(
            service(r).export(key, version, reason or ""),
            headers={"Content-Disposition": "attachment; filename=revision.json"},
        )
