"""Linux loopback supervisor. No process discovery or termination by port."""

import argparse
import json
import os
from pathlib import Path
import secrets
import select
import signal
import socket
import subprocess
import sys
import time
import urllib.request

from filelock import FileLock
from web import config
from web.api.configuration import API_PORT


def stamp(pid):
    # /proc/<pid>/stat field 22. The comm field may contain spaces.
    return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[19]


def stop_owned(record):
    pid = record["pid"]
    try:
        fd = os.pidfd_open(pid)
    except ProcessLookupError:
        return
    try:
        marker = b"WAMITH_CHILD=" + record["marker"].encode()
        proc = Path(f"/proc/{pid}")
        if (
            stamp(pid) != record["start"]
            or marker not in (proc / "environ").read_bytes().split(b"\0")
            or proc.stat().st_uid != os.getuid()
        ):
            raise RuntimeError("تعذر إثبات ملكية العملية. لم تُرسل إشارة.")
        signal.pidfd_send_signal(fd, signal.SIGTERM)
        if not select.select([fd], [], [], 20)[0]:
            raise RuntimeError("لم تتوقف العملية في المهلة.")
    finally:
        os.close(fd)


def start(kind, directory, state):
    port = API_PORT if kind == "api" else int(os.getenv("WAMITH_UI_PORT", "7861"))
    if not 1 <= port <= 65535:
        raise ValueError("المنفذ غير صالح.")
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        probe.bind(("127.0.0.1", port))
    env = dict(
        os.environ,
        WAMITH_CHILD=secrets.token_hex(32),
        GRADIO_ANALYTICS_ENABLED="False",
        HF_HUB_OFFLINE="1",
        WAMITH_NO_BROWSER="1",
        WAMITH_UI_PORT=str(port),
    )
    module = {"api": "web.api.server", "ui": "web.main", "classic": "web.app"}[kind]
    cmd = [sys.executable, "-I", "-B", "-m", module]
    if kind == "ui":
        cmd.append("--no-browser")
    with (directory / (kind + ".log")).open("ab") as log:
        p = subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=log,
            env=env,
            cwd=directory,
            start_new_session=True,
        )
    try:
        url = f"http://127.0.0.1:{port}" + ("/health" if kind == "api" else "/config")
        client = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        deadline = time.monotonic() + 90
        while p.poll() is None and time.monotonic() < deadline:
            try:
                with client.open(url, timeout=2) as r:
                    status = json.load(r)
                ready = (
                    status.get("service") == "waraqa"
                    if kind == "api"
                    else "components" in status
                )
                if ready:
                    break
            except (OSError, ValueError):
                pass
            time.sleep(0.25)
        else:
            raise RuntimeError("تعذر بدء الخدمة. راجع السجل الخاص.")
        metadata = dict(pid=p.pid, start=stamp(p.pid), marker=env["WAMITH_CHILD"])
        with state.open("x") as f:
            json.dump(metadata, f)
    except BaseException:
        if p.poll() is None:
            p.terminate()
            p.wait(20)
        raise
    print(f"http://127.0.0.1:{port}")


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["start", "stop"])
    parser.add_argument("kind", choices=["ui", "api", "classic"])
    args = parser.parse_args()
    directory = config.STUDIO_HOME / "private" / "services"
    directory.mkdir(parents=True, exist_ok=True)
    state = directory / (args.kind + ".json")
    with FileLock(str(state) + ".lock", timeout=5):
        if args.action == "start":
            if state.exists():
                raise RuntimeError("تحقق من سجل التشغيل السابق أولاً.")
            start(args.kind, directory, state)
        elif state.exists():
            stop_owned(json.loads(state.read_text()))
            state.unlink()


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, ValueError, KeyError, TimeoutError):
        sys.exit("تعذر التحكم بالخدمة. تحقق من المنفذ وسجل الملكية الخاص.")
