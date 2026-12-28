"""Loopback FastAPI server for Open WebUI and direct document clients."""

import argparse
import asyncio
import contextlib
import hashlib
import hmac
import os
import re
import secrets
import tempfile
from dataclasses import replace
from pathlib import Path
from typing import Annotated
from urllib.parse import unquote

import uvicorn
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from filelock import FileLock
from starlette.datastructures import UploadFile

from web import config
from web.core.book_manager import write_json

from .configuration import API_PORT, PRIVATE, get_options, issue_key, model_choices, resolve_reader, valid_key
from .documents import InvalidDocument, identify
from .jobs import Job, Queue

CONTROL = PRIVATE / "control.json"
INSTANCE = hashlib.sha256(str(PRIVATE).encode()).hexdigest()[:16]
TEMP = PRIVATE / "temporary"


async def expire_results(queue):
    while True:
        await asyncio.sleep(15)
        with queue.lock:
            queue.prune()


@contextlib.asynccontextmanager
async def lifespan(app):
    TEMP.mkdir(parents=True, exist_ok=True)
    with FileLock(str(PRIVATE / "instance.lock"), timeout=0):
        for file in TEMP.glob("upload-*.*"):
            file.unlink(missing_ok=True)
        app.state.queue = Queue()
        cleanup = asyncio.create_task(expire_results(app.state.queue))
        try:
            yield
        finally:
            cleanup.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await cleanup
            await asyncio.to_thread(app.state.queue.close)


app = FastAPI(title="Waraqa OCR API", version="1.0", lifespan=lifespan, docs_url=None, redoc_url=None)
swagger = Path(os.getenv("APPDATA", "")) / "open-webui/python/Lib/site-packages/open_webui/static/swagger-ui"
if swagger.is_dir():
    app.mount("/swagger", StaticFiles(directory=swagger), name="swagger")


@app.get("/docs", include_in_schema=False)
def docs():
    if not swagger.is_dir():
        return JSONResponse(app.openapi())
    return get_swagger_ui_html(
        openapi_url="/openapi.json",
        title=app.title,
        swagger_js_url="/swagger/swagger-ui-bundle.js",
        swagger_css_url="/swagger/swagger-ui.css",
        swagger_favicon_url="data:,",
        swagger_ui_parameters={"validatorUrl": None, "persistAuthorization": False},
    )


@app.exception_handler(InvalidDocument)
async def invalid(request, exc):
    return JSONResponse({"detail": str(exc)}, status_code=exc.status)


async def authenticate(
    request: Request, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))]
):
    if not credentials or not valid_key(credentials.credentials):
        raise HTTPException(401, "مفتاح API مفقود أو غير صالح.", headers={"WWW-Authenticate": "Bearer"})


@app.get("/health")
def health(request: Request):
    try:
        opts = get_options()
        selected, _ = resolve_reader(opts.model)
        ready = all(
            (config.MODEL_DIR / "book" / (name + ".onnx")).is_file()
            for name in ("lines", "layout", "tables", "english", "couplets")
        )
    except (ValueError, OSError):
        selected, ready = None, False
    with request.app.state.queue.lock:
        loaded = [r.name for r in request.app.state.queue.readers + request.app.state.queue.busy_readers if r.name]
    return {
        "service": "waraqa",
        "instance": INSTANCE,
        "ready": ready,
        "model": selected,
        "loaded": loaded,
    }


@app.get("/v1/models", dependencies=[Depends(authenticate)])
def models():
    return {"models": model_choices()[1:], "default": resolve_reader(get_options().model)[0]}


@app.get("/v1/stats", dependencies=[Depends(authenticate)])
def stats(request: Request):
    return request.app.state.queue.stats()


def options_for(request):
    options = get_options()
    if request.url.path == "/process":
        return options
    params = request.query_params
    try:
        return replace(
            options, **{k: params[k] for k in ("profile", "mode", "output", "model") if k in params}
        ).validate()
    except (ValueError, OSError) as exc:
        raise InvalidDocument("إعدادات القراءة أو النموذج غير صالحين.", 400) from exc


def filename_for(value):
    name = unquote(value or "", errors="replace").replace("\\", "/").split("/")[-1]
    name = re.sub(r"[\x00-\x1f\x7f]", "", name).strip()
    return name[-240:] or "document"


async def upload(request, retain):
    options = options_for(request)
    limit = options.max_mb * 1024 * 1024
    mime = request.headers.get("content-type", "")
    multipart = mime.startswith("multipart/form-data") and request.url.path != "/process"
    length = request.headers.get("content-length")
    if length and (not length.isdigit() or int(length) > limit + (65536 if multipart else 0)):
        raise InvalidDocument("حجم الملف يتجاوز الحد المسموح.", 413)
    name = filename_for(request.headers.get("x-filename"))
    fd, temp_name = tempfile.mkstemp(dir=TEMP, prefix="upload-", suffix=".bin")
    path = Path(temp_name)
    try:
        size = 0
        with os.fdopen(fd, "wb") as handle:
            if multipart:
                if not length:
                    raise InvalidDocument("يجب تحديد حجم الطلب عند رفع ملف متعدد الأجزاء.", 411)
                async with request.form(max_files=1, max_fields=0, max_part_size=limit) as form:
                    file = form.get("file")
                    if not isinstance(file, UploadFile):
                        raise InvalidDocument("حقل الملف المطلوب هو file.", 400)
                    name, mime = filename_for(file.filename), file.content_type or ""
                    while chunk := await file.read(1024 * 1024):
                        size += len(chunk)
                        if size > limit:
                            raise InvalidDocument("حجم الملف يتجاوز الحد المسموح.", 413)
                        handle.write(chunk)
            else:
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > limit:
                        raise InvalidDocument("حجم الملف يتجاوز الحد المسموح.", 413)
                    handle.write(chunk)
        if not size:
            raise InvalidDocument("الملف فارغ.", 400)
        try:
            ext = await asyncio.to_thread(identify, path, name, mime)
        except InvalidDocument:
            raise
        except Exception as exc:
            raise InvalidDocument() from exc
        target = path.with_suffix(ext)
        path.rename(target)
        path = target
        job = Job(path, name, mime, options, retain)
        request.app.state.queue.submit(job)
        return job
    except BaseException:
        path.unlink(missing_ok=True)
        raise


RAW_FILE = {
    "requestBody": {
        "required": True,
        "content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}},
    },
    "parameters": [{"name": "X-Filename", "in": "header", "schema": {"type": "string"}}],
}
FORM_FILE = {
    "requestBody": {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "properties": {"file": {"type": "string", "format": "binary"}},
                    "required": ["file"],
                }
            }
        },
    }
}


@app.put(
    "/process",
    dependencies=[Depends(authenticate)],
    summary="Open WebUI External Document Loader",
    openapi_extra=RAW_FILE,
)
@app.post(
    "/v1/extract", dependencies=[Depends(authenticate)], summary="Raw file or multipart file", openapi_extra=FORM_FILE
)
async def process(request: Request, response: Response):
    job = await upload(request, False)
    try:
        while not job.done.is_set():
            if await request.is_disconnected():
                job.cancelled.set()
                return Response(status_code=499)
            await asyncio.sleep(0.08)
    except asyncio.CancelledError:
        job.cancelled.set()
        raise
    response.headers["X-Request-ID"] = job.id
    if job.error:
        return JSONResponse({"detail": job.error, "request_id": job.id}, status_code=job.code)
    return job.result


@app.post("/v1/jobs", status_code=202, dependencies=[Depends(authenticate)], openapi_extra=FORM_FILE)
async def start_job(request: Request):
    job = await upload(request, True)
    return {"id": job.id, "status": job.state}


@app.get("/v1/jobs", dependencies=[Depends(authenticate)])
def active_jobs(request: Request):
    return request.app.state.queue.live()


@app.get("/v1/jobs/{key}", dependencies=[Depends(authenticate)])
def job_result(key: str, request: Request):
    return request.app.state.queue.get(key).info()


@app.delete("/v1/jobs/{key}", dependencies=[Depends(authenticate)])
def cancel_job(key: str, request: Request):
    return request.app.state.queue.cancel(key)


@app.post("/internal/{action}", include_in_schema=False)
def control(action: str, request: Request):
    token = getattr(request.app.state, "control", "")
    if not token or not hmac.compare_digest(token, request.headers.get("x-waraqa-control", "")):
        raise HTTPException(403, "صلاحية الإدارة مطلوبة.")
    if action == "stats":
        return request.app.state.queue.stats()
    if action == "cancel":
        return request.app.state.queue.cancel(request.query_params.get("id"), admin=True)
    if action == "stop":
        request.app.state.server.should_exit = True
        return {"status": "stopping"}
    raise HTTPException(404)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--create-key", action="store_true", help="Issue a new client key and exit")
    parser.add_argument("--port", type=int, default=API_PORT)
    args = parser.parse_args()
    if args.create_key:
        print(issue_key())
        return
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    PRIVATE.mkdir(parents=True, exist_ok=True)
    with FileLock(str(PRIVATE / "server.lock"), timeout=0):
        server = uvicorn.Server(
            uvicorn.Config(
                app,
                host="127.0.0.1",
                port=args.port,
                access_log=False,
                proxy_headers=False,
                timeout_graceful_shutdown=8,
            )
        )
        app.state.server = server
        app.state.control = secrets.token_urlsafe(32)
        write_json(CONTROL, {"token": app.state.control, "port": args.port})
        try:
            server.run()
        finally:
            CONTROL.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
