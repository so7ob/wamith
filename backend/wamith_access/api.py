"""Same-origin connected application. No sample or legacy authentication fallback."""

import secrets, os, json, time
from pathlib import Path
from typing import Literal
from fastapi import FastAPI, Request, Response, APIRouter
from fastapi.responses import JSONResponse, RedirectResponse, FileResponse
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy.exc import IntegrityError
from wamith_data.database import engine
from . import core as service, providers as p
from .core import query, setting, event, sha
from . import directory, roles, routes

app = FastAPI(title="Wamith", version="1.0", docs_url=None, redoc_url=None)
api = APIRouter(
    prefix="/api/v1",
    responses={
        401: {"description": "No active session"},
        403: {"description": "Not permitted"},
        409: {"description": "Conflicting change"},
        422: {"description": "Invalid input"},
        503: {"description": "Dependency unavailable"},
    },
)
COOKIE = "__Host-wamith"
FLOW = "__Host-flow"


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Password(Input):
    login: str = Field(min_length=1, max_length=100)
    password: SecretStr = Field(min_length=1, max_length=512)


class Connector(Input):
    provider: Literal["LDAP", "Keycloak"]
    broken: bool = False


class Activation(Input):
    provider: Literal["LDAP", "Keycloak"]
    ticket: str = Field(min_length=16, max_length=100)


def deny(r, status):
    if r.url.path.endswith("/callback"):
        return RedirectResponse("/#denied/" + r.state.trace, 303)
    return JSONResponse(
        {"error": "تعذّر إتمام الطلب", "trace": r.state.trace}, status_code=status
    )


@app.exception_handler(RequestValidationError)
async def invalid(r, exc):
    return deny(r, 422)


@app.middleware("http")
async def request(r: Request, call_next):
    r.state.trace = secrets.token_hex(10)
    r.state.actor = None
    try:
        if (
            r.headers.get("host") != p.AUTHORITY
            or r.url.scheme != "https"
            or (
                r.method != "GET"
                and (
                    r.headers.get("origin") != p.ORIGIN
                    or r.headers.get("x-wamith") != "1"
                )
            )
        ):
            raise PermissionError()
        if r.url.path.startswith("/api/v1/"):
            with engine().begin() as c:
                r.state.c = c
                response = await call_next(r)
        else:
            response = await call_next(r)
    except Exception as exc:
        status = (
            403
            if isinstance(exc, PermissionError)
            else 401
            if isinstance(exc, NoSession)
            else 409
            if isinstance(exc, (ValueError, IntegrityError))
            else 503
        )
        response = deny(r, status)
        if isinstance(exc, tasks.UnsupportedReader):
            response.headers["X-Wamith-Reason"] = "reader"
        try:
            with engine().begin() as c:
                route = r.scope.get("route")
                event(
                    c,
                    r.state.actor,
                    getattr(route, "name", "reject"),
                    sha(
                        str(
                            r.path_params.get(
                                "key", r.path_params.get("account", "request")
                            )
                        )
                    )[:24],
                    r.state.trace,
                    "denied",
                    str(status),
                )
        except Exception:
            response = deny(r, 503)
    if os.getenv("WAMITH_INSTANCE") and r.url.path.startswith("/api/v1/work/"):
        route = getattr(r.scope.get("route"), "name", "unknown")
        print(
            json.dumps(
                dict(
                    event=route,
                    at=time.time(),
                    trace=r.state.trace,
                    state=response.status_code,
                )
            ),
            flush=True,
        )
    response.headers.update(
        {
            "Cache-Control": "no-store, private",
            "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "Content-Security-Policy": "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; font-src data:; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
            "X-Trace": r.state.trace,
        }
    )
    return response


class NoSession(Exception):
    pass


def actor(r, admin=False):
    try:
        u = service.principal(r.state.c, r.cookies.get(COOKIE, ""))
    except PermissionError:
        raise NoSession() from None
    r.state.actor = u.id
    if admin and u.role != "admin":
        raise PermissionError()
    return u


def cookie(response, name, value, age):
    response.set_cookie(
        name, value, secure=True, httponly=True, samesite="lax", max_age=age, path="/"
    )


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(Path(os.environ["WAMITH_UI"]) / "index.html")


@api.get("/mode")
def mode(r: Request):
    return {"provider": setting(r.state.c).provider}


@api.get("/me")
def me(r: Request):
    return dict(actor(r))


@api.post("/ldap")
def ldap(r: Request, body: Password, response: Response):
    c = r.state.c
    if setting(c).provider != "LDAP":
        raise PermissionError()
    rows = p.directory(body.login, body.password.get_secret_value())
    if len(rows) != 1 or not rows[0]["enabled"]:
        raise PermissionError()
    cookie(
        response,
        COOKIE,
        service.session(c, "LDAP", rows[0]["subject"], r.state.trace),
        1800,
    )
    return {"ok": True}


@api.post("/oidc")
def oidc(r: Request, response: Response):
    c = r.state.c
    i = setting(c)
    if i.provider != "Keycloak":
        raise PermissionError()
    state, browser, nonce, verifier = [secrets.token_urlsafe(44) for _ in range(4)]
    query(c, "DELETE FROM oidc_flow WHERE expires<=now()")
    query(
        c,
        "INSERT INTO oidc_flow(digest,browser,nonce,verifier,generation) VALUES(:d,:b,:n,:v,:g)",
        d=sha(state),
        b=sha(browser),
        n=nonce,
        v=verifier,
        g=i.generation,
    )
    cookie(response, FLOW, browser, 180)
    return {"location": p.authorization(state, nonce, verifier)}


@api.get("/callback")
def callback(r: Request, code: str, state: str, iss: str = ""):
    c = r.state.c
    i = setting(c)
    if i.provider != "Keycloak" or (iss and iss != p.ISSUER):
        raise PermissionError()
    flow = query(
        c,
        """DELETE FROM oidc_flow WHERE digest=:d AND browser=:b AND expires>now()
        AND generation=:g RETURNING nonce,verifier""",
        d=sha(state),
        b=sha(r.cookies.get(FLOW, "")),
        g=i.generation,
    ).first()
    if not flow:
        raise PermissionError()
    try:
        subject = p.exchange(code, flow.nonce, flow.verifier)
    except Exception:
        event(c, None, "oidc", "Keycloak", r.state.trace, "denied")
        return deny(r, 403)
    out = RedirectResponse("/", 303)
    cookie(out, FLOW, "", 0)
    cookie(out, COOKIE, service.session(c, "Keycloak", subject, r.state.trace), 1800)
    return out


@api.post("/logout")
def logout(r: Request, response: Response):
    c = r.state.c
    row = query(
        c,
        "DELETE FROM web_session WHERE digest=:d RETURNING account",
        d=sha(r.cookies.get(COOKIE, "")),
    ).first()
    if row:
        event(c, row.account, "logout", "local", r.state.trace)
    cookie(response, COOKIE, "", 0)
    cookie(response, FLOW, "", 0)
    return {"ok": True}


@api.post("/provider/check")
def preview(r: Request, body: Connector):
    u = actor(r, True)
    c = r.state.c
    rows, digest = service.overview(c, body.provider, body.broken)
    if body.broken or not any(x["ok"] and x["account"] == u.id for x in rows):
        raise PermissionError()
    token = secrets.token_urlsafe(24)
    query(
        c,
        "INSERT INTO connector_preview(id,actor,provider,generation,digest) VALUES(:t,:a,:p,:g,:d)",
        t=sha(token),
        a=u.id,
        p=body.provider,
        g=u.generation,
        d=digest,
    )
    event(c, u.id, "preview", body.provider, r.state.trace)
    return dict(
        ticket=token,
        total=len(rows),
        active=sum(d["ok"] for d in rows),
        issuer=p.ISSUERS[body.provider],
    )


@api.post("/provider/activate")
def switch(r: Request, body: Activation):
    return service.activate(
        r.state.c, actor(r, True), body.provider, r.state.trace, sha(body.ticket)
    )


@api.post("/provider/sync")
def sync(r: Request):
    u = actor(r, True)
    return service.activate(r.state.c, u, u.provider, r.state.trace)


directory.register(api, actor)
roles.register(api, actor)
routes.register(api, actor)
from . import tasks, dispatch, limits, updates

tasks.register(api, actor)
dispatch.register(api, actor)
limits.register(api, actor)
updates.register(api, actor)
app.include_router(api)
