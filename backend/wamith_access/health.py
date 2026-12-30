"""Single-process lab telemetry. No outbound probes, secrets or document payloads."""

import os, json, time, subprocess, shutil, threading
from pathlib import Path
from wamith_worker.metrics import sample

boot = time.time()
reports = {}
mutex = threading.Lock()
gpu_at = 0
gpu = None


def observe(request, name):
    raw = request.headers.get("x-wamith-sample", "")
    if not raw or len(raw) > 512:
        return
    try:
        v = json.loads(raw)
        if not (
            isinstance(v["instance"], str)
            and len(v["instance"]) == 32
            and int(v["instance"], 16) >= 0
        ):
            return
        values = {k: v[k] for k in ("pid", "rss", "cpu_seconds", "started", "measured")}
        if not all(
            type(x) in (int, float) and 0 <= x < 10**16 for x in values.values()
        ):
            return
        with mutex:
            reports[name] = {**values, "instance": v["instance"], "seen": time.time()}
    except (KeyError, TypeError, ValueError):
        return


def device(now):
    global gpu_at, gpu
    ram = {}
    try:
        for raw in Path("/proc/meminfo").read_text().splitlines():
            key, value = raw.split(":", 1)
            if key in ("MemTotal", "MemAvailable"):
                ram[key] = int(value.split()[0]) * 1024
    except OSError:
        pass
    if now - gpu_at > 10:
        gpu_at = now
        try:
            result = subprocess.run(
                [
                    "nvidia-smi",
                    "--query-gpu=utilization.gpu,memory.used,memory.total",
                    "--format=csv,noheader,nounits",
                ],
                capture_output=True,
                text=True,
                timeout=1,
                check=True,
            )
            gpu = [list(map(int, v.split(","))) for v in result.stdout.splitlines()]
        except (ValueError, OSError, subprocess.SubprocessError):
            gpu = None
    disk = shutil.disk_usage(os.environ["WAMITH_STORAGE"])
    return dict(
        id="lab-1",
        measured=now,
        cores=os.cpu_count(),
        load=os.getloadavg()[0],
        memory=ram.get("MemTotal"),
        available=ram.get("MemAvailable"),
        disk=disk.total,
        free=disk.free,
        gpu=gpu,
    )


def snapshot(slots):
    now = time.time()
    configured = os.getenv("WAMITH_SLOTS", "").split(",")
    targets = configured if configured != [""] else [s.name for s in slots]
    by_name = {s.name: s for s in slots}
    with mutex:
        samples = {k: reports[k] for k in targets if k in reports}
    last = max(samples.values(), key=lambda r: r["started"], default={})
    active = {
        k: v
        for k, v in samples.items()
        if now - v["seen"] < 15
        and v["instance"] == last["instance"]
        and k in by_name
        and by_name[k].responding
    }
    state = (
        "disconnected"
        if not active
        else "ready"
        if len(active) == len(targets)
        else "degraded"
    )
    return dict(
        app=dict(
            **sample(),
            started=float(os.getenv("WAMITH_STARTED", str(boot))),
            instance=os.getenv("WAMITH_INSTANCE"),
            state="ready",
        ),
        processing=dict(
            instance=last.get("instance"),
            started=last.get("started"),
            state=state,
            measured=now,
            seen=max((x["seen"] for x in samples.values()), default=None),
            slots=samples,
            configured=targets,
            active=list(active),
            cpu_seconds=sum(x["cpu_seconds"] for x in active.values())
            if active
            else None,
            rss=sum(x["rss"] for x in active.values()) if active else None,
        ),
        host=device(now),
    )
