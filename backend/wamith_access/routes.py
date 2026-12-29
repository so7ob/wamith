"""HTTP contracts for the connected library."""

from uuid import UUID
from fastapi import Request, Response, Query
from pydantic import Field, BaseModel, ConfigDict
from .books import Library


class Version(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=100000)
    operation: UUID
    parent: str | None = Field(default=None, min_length=1, max_length=80)


def register(api, actor):
    def service(r):
        return Library(r.state.c, actor(r), r.state.trace)

    @api.get("/books")
    def books(r: Request, q: str = Query("", max_length=120), deleted: bool = False):
        """Personal library and count for the current session."""
        return service(r).search(q, deleted)

    @api.get("/books/{key}")
    def details(r: Request, key: str):
        return service(r).details(key)

    @api.get("/books/{key}/original", response_class=Response)
    def original(r: Request, key: str):
        return Response(
            service(r).original(key),
            media_type="application/octet-stream",
            headers={"Content-Disposition": "attachment; filename=original.bin"},
        )

    @api.get("/books/{key}/pages/{page}")
    def page(r: Request, key: str, page: str):
        """Reading, measured confidence, geometry, corrections and immutable versions."""
        return service(r).page(key, page)

    @api.get("/books/{key}/pages/{page}/compare")
    def compare(r: Request, key: str, page: str):
        return service(r).compare(key, page)

    @api.post("/books/{key}/pages/{page}/versions")
    def save(r: Request, key: str, page: str, body: Version):
        """Append a page version idempotently. An operation ID cannot be reused with other content."""
        return {
            "id": service(r).save(
                key, page, {"text": body.text}, str(body.operation), body.parent
            )
        }
