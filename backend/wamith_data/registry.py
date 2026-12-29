"""Administrative catalog. A file, source occurrence and logical model are distinct."""

from collections import Counter
from pathlib import Path

from sqlalchemy import select, text

from . import schema as t
from .library import put
from .storage import digest, lock


def inventory(directory):
    base = Path(directory).resolve(strict=True)
    rows = []
    excluded = Counter()
    for p in sorted(base.rglob("*")):
        if p.suffix.lower() not in {".onnx", ".safetensors", ".pt", ".pth"}:
            continue
        rel = p.relative_to(base)
        if ".venv" in rel.parts:
            excluded[p.suffix] += 1
            continue
        if not p.is_file() or p.is_symlink() or p.resolve() != p:
            raise ValueError("invalid weight path")
        rows.append(
            dict(
                relative=rel.as_posix(),
                sha256=digest(p.read_bytes()),
                size=p.stat().st_size,
            )
        )
    return rows, dict(excluded)


def register(
    c,
    store,
    org,
    content,
    *,
    name,
    version,
    usage,
    format,
    resource,
    source_key,
    location_digest,
    experiment=None,
    checkpoint=None,
):
    lock(c, org + "/catalog")
    previous = c.execute(
        text(
            "SELECT b.*,a.digest FROM weight_binding b JOIN artifact a ON b.artifact=a.id WHERE b.org=:o AND b.source_key=:k"
        ),
        dict(o=org, k=source_key),
    ).one_or_none()
    if previous:
        if previous.digest != digest(content) or previous.usage != usage:
            raise ValueError("conflicting source")
        return previous.model
    artifact = store.save(c, org, None, "models", content)
    key = put(c, t.model, org=org, name=name, version=version, purpose=usage)
    c.execute(
        text("""INSERT INTO weight_binding
        (org,model,artifact,usage,format,resource,experiment,checkpoint,source_key,location_digest)
        VALUES (:org,:model,:artifact,:usage,:format,:resource,:experiment,:checkpoint,:source_key,:location_digest)"""),
        dict(
            org=org,
            model=key,
            artifact=artifact,
            usage=usage,
            format=format,
            resource=resource,
            experiment=experiment,
            checkpoint=checkpoint,
            source_key=source_key,
            location_digest=location_digest,
        ),
    )
    return key


def choose(c, org, model, usage="reader"):
    c.execute(
        text("""INSERT INTO model_default (org,usage,model) VALUES (:org,:usage,:model)
        ON CONFLICT(org,usage) DO UPDATE SET model=excluded.model"""),
        dict(org=org, usage=usage, model=model),
    )


def resolve(c, store, org, usage, *, job=None):
    if job:
        model = c.scalar(
            select(t.job.c.model).where(t.job.c.org == org, t.job.c.id == job)
        )
    else:
        model = c.scalar(
            text("SELECT model FROM model_default WHERE org=:org AND usage=:usage"),
            dict(org=org, usage=usage),
        )
    artifact = c.execute(
        text("""SELECT a.* FROM weight_binding b JOIN artifact a ON a.id=b.artifact
        WHERE b.org=:org AND b.model=:model AND b.usage=:usage AND a.bucket='models' """),
        dict(org=org, model=model, usage=usage),
    ).one_or_none()
    if not artifact:
        raise LookupError("no model for this context")
    return model, store.read(artifact)
