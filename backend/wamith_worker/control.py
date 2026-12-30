"""Linux loopback review supervisor. Uses an operator-owned, external run directory."""

import argparse
import fcntl
import http.client
import json
import os
import resource
import signal
import socket
import ssl
import subprocess
import sys
import time
import uuid
from pathlib import Path

os.umask(0o077)
root = Path(os.environ["WAMITH_RUN"])
script = Path(__file__).resolve()
services = ("app", "processing")
clean = dict(
    PATH="/usr/bin:/bin",
    LANG="C.UTF-8",
    PYTHONDONTWRITEBYTECODE="1",
    PYTHONNOUSERSITE="1",
)
if (
    not root.is_absolute()
    or root.resolve() != root
    or root.stat().st_uid != os.geteuid()
    or root.stat().st_mode & 0o077
):
    raise SystemExit("Operator-owned private WAMITH_RUN required")
config = json.loads((root / "lab.json").read_text())
slots = config["slots"]
if (
    not slots
    or not all(x.isidentifier() for x in slots)
    or config["app"]["env"].get("WAMITH_HOST", "127.0.0.1") != "127.0.0.1"
):
    raise SystemExit("Invalid local configuration")
port = int(config["app"]["env"].get("WAMITH_PORT", 8543))
if not 1024 <= port < 65536:
    raise SystemExit("Invalid port")


def store(file, data):
    temp = root / (file + ".tmp")
    temp.write_text(json.dumps(data))
    temp.replace(root / file)


def proc(pid):
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    except (ProcessLookupError, FileNotFoundError):
        return []


def active(key):
    file = root / (key + ".pid")
    if not file.exists():
        return None
    item = json.loads(file.read_text())
    pid = item["pid"]
    info = proc(pid)
    if not info or info[0] == "Z":
        return None
    try:
        token = ("WAMITH_INSTANCE=" + item["instance"]).encode()
        env = Path(f"/proc/{pid}/environ").read_bytes().split(b"\0")
        if (
            info[19] == item["ticks"]
            and os.getpgid(pid) == pid
            and token in env
            and item["service"] == key
        ):
            return item
    except (ProcessLookupError, FileNotFoundError):
        return None
    raise SystemExit("Foreign or reused PID. Refusing to signal it.")


def limit(task):
    def apply():
        os.umask(0o077)
        os.nice(task.get("nice", 0))
        if task.get("memory_mib"):
            cap = int(task["memory_mib"]) * 1024**2
            resource.setrlimit(resource.RLIMIT_AS, (cap, cap))
        if task.get("cores"):
            os.sched_setaffinity(0, task["cores"])

    return apply


def child(name, item, args, env, leader=False):
    home = Path(item["home"])
    if not home.is_absolute() or home.is_symlink():
        raise ValueError("invalid home")
    creds = {}
    if "uid" in item:
        if not item["uid"]:
            raise ValueError("invalid worker uid")
        creds = dict(user=item["uid"], group=item["uid"], extra_groups=[])
    with (root / (name + ".log")).open("ab") as log:
        return subprocess.Popen(
            args,
            env=dict(clean, HOME=str(home), TMPDIR=str(home), **env),
            cwd=home,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=log,
            start_new_session=leader,
            preexec_fn=limit(item),
            **creds,
        )


def manage():
    alive = True
    pool = {}

    def halt(*unused):
        nonlocal alive
        alive = False

    signal.signal(signal.SIGTERM, halt)
    signal.signal(signal.SIGINT, halt)
    try:
        while alive:
            for key, item in slots.items():
                slot = pool.get(key)
                if slot and slot.poll() is not None:
                    del pool[key]
                    slot = None
                if (root / (key + ".paused")).exists():
                    if slot:
                        slot.terminate()
                    continue
                if slot is None:
                    home = Path(item["home"])
                    env = dict(
                        config["processing"]["env"],
                        WAMITH_INSTANCE=os.environ["WAMITH_INSTANCE"],
                        WAMITH_STARTED=os.environ["WAMITH_STARTED"],
                        OMP_NUM_THREADS="2",
                        OPENBLAS_NUM_THREADS="1",
                    )
                    pool[key] = child(
                        key,
                        item,
                        [
                            config["processing"]["python"],
                            "-B",
                            "-u",
                            "-m",
                            "wamith_worker",
                            "--name",
                            key,
                            "--home",
                            str(home),
                            "--poll",
                            str(config.get("poll", 2)),
                        ],
                        env,
                    )
            store(
                "children.json",
                dict(
                    instance=os.environ["WAMITH_INSTANCE"],
                    updated=time.time(),
                    children={k: p.pid for k, p in pool.items()},
                ),
            )
            time.sleep(0.5)
    finally:
        for p in pool.values():
            if p.poll() is None:
                p.terminate()
        for p in pool.values():
            try:
                p.wait(4)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()


def start(key):
    if active(key):
        return
    item = config[key]
    env = dict(WAMITH_INSTANCE=uuid.uuid4().hex, WAMITH_STARTED=str(time.time()))
    if key == "app":
        with socket.socket() as test:
            test.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            test.bind(("127.0.0.1", port))
        cmd = [item["python"], "-B", "-u", "-m", "wamith_access.serve"]
        env.update(item["env"], WAMITH_SLOTS=",".join(slots))
    else:
        cmd = [sys.executable, "-IB", str(script), "manage"]
        env.update(WAMITH_RUN=str(root))
    p = child(key, item, cmd, env, True)
    store(
        key + ".pid",
        dict(
            service=key,
            instance=env["WAMITH_INSTANCE"],
            started=float(env["WAMITH_STARTED"]),
            pid=p.pid,
            ticks=proc(p.pid)[19],
            version=config["version"],
        ),
    )
    time.sleep(0.25)
    if p.poll() is not None:
        raise SystemExit("Service startup failed")


def stop(key):
    item = active(key)
    if not item:
        return
    # A live, verified session leader owns the group. Never signal an unverified PID.
    os.killpg(item["pid"], signal.SIGTERM)
    for _ in range(100):
        if not active(key):
            return
        time.sleep(0.1)
    raise SystemExit("Service did not stop cleanly")


def status(key):
    item = active(key)
    if not item:
        return dict(service=key, state="stopped")
    if key == "app":
        con = http.client.HTTPSConnection(
            "127.0.0.1",
            port,
            context=ssl.create_default_context(cafile=config["ca"]),
            timeout=3,
        )
        try:
            con.request("GET", "/api/v1/mode")
            state = "ready" if con.getresponse().status == 200 else "degraded"
        except (OSError, http.client.HTTPException):
            state = "disconnected"
        finally:
            con.close()
        return dict(**item, state=state)
    path = root / "children.json"
    data = json.loads(path.read_text()) if path.exists() else {}
    children = (
        data.get("children", {}) if data.get("instance") == item["instance"] else {}
    )
    running = {}
    for name, settings in slots.items():
        wall = Path(settings["home"]) / "connected"
        try:
            stamp = wall.lstat().st_mtime
        except FileNotFoundError:
            stamp = 0
        pid = children.get(name)
        stats = proc(pid) if pid else []
        ready = bool(
            stats
            and stats[0] not in ("T", "Z")
            and int(stats[1]) == item["pid"]
            and stamp >= item["started"]
            and time.time() - stamp < 15
        )
        running[name] = dict(
            pid=pid, connected=stamp or None, ready=ready, queues=settings["queues"]
        )
    n = sum(x["ready"] for x in running.values())
    return dict(
        **item,
        children=running,
        state="disconnected" if not n else "ready" if n == len(slots) else "degraded",
    )


def main():
    p = argparse.ArgumentParser()
    p.add_argument(
        "action",
        choices=[
            "init",
            "start",
            "status",
            "ready",
            "restart",
            "stop",
            "logs",
            "pause",
            "resume",
            "manage",
        ],
    )
    p.add_argument(
        "target", nargs="?", default="all", choices=[*services, "all", *slots]
    )
    args = p.parse_args()
    if args.action == "manage":
        return manage()
    with (root / "control.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if args.action in ("pause", "resume"):
            if args.target not in slots:
                p.error("choose a worker slot")
            flag = root / (args.target + ".paused")
            if args.action == "pause":
                flag.touch()
            else:
                flag.unlink(missing_ok=True)
            args.target = "processing"
        elif args.target in slots and args.action != "logs":
            p.error("use pause or resume for one slot")
        if args.action == "init":
            for x in services:
                if not Path(config[x]["python"]).is_file():
                    raise SystemExit("missing runtime")
            for k, slot in slots.items():
                auth = Path(slot["home"]) / (k + ".auth")
                if auth.is_symlink() or auth.stat().st_mode & 0o077:
                    raise SystemExit("unsafe credential")
            store(
                "initialized.json", dict(version=config["version"], slots=list(slots))
            )
        targets = services if args.target == "all" else (args.target,)
        if args.action == "logs":
            for key in (
                ["app", "processing", *slots]
                if args.target == "all"
                else list(slots)
                if args.target == "processing"
                else targets
            ):
                log = root / (key + ".log")
                if not log.exists():
                    continue
                for line in log.read_text(errors="replace").splitlines()[-30:]:
                    try:
                        row = json.loads(line)
                    except ValueError:
                        continue
                    print(
                        json.dumps(
                            dict(
                                service=key,
                                **{
                                    k: row[k]
                                    for k in (
                                        "event",
                                        "at",
                                        "task",
                                        "trace",
                                        "generation",
                                        "unit",
                                        "journey",
                                        "attempt",
                                        "state",
                                    )
                                    if k in row
                                },
                            )
                        )
                    )
            return
        if args.action in ("stop", "restart"):
            for key in reversed(targets):
                stop(key)
        if args.action in ("start", "restart"):
            if not (root / "initialized.json").exists():
                raise SystemExit("run init first")
            for key in targets:
                start(key)
        for i in range(60 if args.action in ("start", "restart", "ready") else 1):
            result = {k: status(k) for k in targets}
            if all(x["state"] == "ready" for x in result.values()):
                break
            if args.action in ("start", "restart", "ready"):
                time.sleep(0.25)
        print(json.dumps(dict(at=time.time(), host="lab-1", **result)))
        if args.action == "ready" and any(
            x["state"] != "ready" for x in result.values()
        ):
            raise SystemExit(1)


if __name__ == "__main__":
    main()
