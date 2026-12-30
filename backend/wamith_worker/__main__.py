"""Run a single local compute slot with bounded execution and an isolated scratch directory."""

import argparse
import fcntl
import http.client
import json
import multiprocessing as mp
import os
import shutil
import ssl
import tempfile
import time
from pathlib import Path

from .metrics import sample
from .compute import child, digest, encode


def note(event, job=None, **kw):
    entry = {"event": event, "at": time.time(), **kw}
    if job:
        entry.update(
            job["lease"],
            journey=job["journey"],
            attempt=job["attempt"],
            number=job["number"],
        )
    print(encode(entry).decode(), flush=True)


class Refused(Exception):
    pass


class Service:
    def __init__(self, home, name):
        self.home = home
        self.engine_pid = None
        self.host = os.getenv("WAMITH_WORK_HOST", "127.0.0.1")
        self.port = int(os.getenv("WAMITH_WORK_PORT", "8543"))
        self.instance = os.getenv("WAMITH_INSTANCE", os.urandom(16).hex())
        self.started = float(os.getenv("WAMITH_STARTED", str(time.time())))
        self.tls = ssl.create_default_context(
            cafile=os.getenv("WAMITH_WORK_CA", str(home / "ca.crt"))
        )
        file = home / (name + ".auth")
        if file.is_symlink() or file.stat().st_mode & 0o077:
            raise PermissionError()
        self.headers = {
            "origin": "https://"
            + os.getenv("WAMITH_AUTHORITY", f"{self.host}:{self.port}"),
            "content-type": "application/json",
            "x-wamith": "1",
            "x-worker": name,
            "authorization": "Bearer " + file.read_text().strip(),
        }

    def post(self, action, body):
        self.headers["host"] = self.headers["origin"][8:]
        self.headers["x-wamith-sample"] = json.dumps(
            dict(
                **sample(self.engine_pid), instance=self.instance, started=self.started
            )
        )
        h = http.client.HTTPSConnection(
            self.host, self.port, context=self.tls, timeout=8
        )
        try:
            h.request("POST", "/api/v1/work/" + action, encode(body), self.headers)
            r = h.getresponse()
            if r.status >= 500:
                raise OSError()
            if r.status != 200:
                raise Refused()
            value = json.loads(r.read())
            (self.home / "connected").touch()
            return value, r.getheader("x-trace")
        finally:
            h.close()


def process(service, job, home, pipe, timeout):
    lease = job["lease"]
    with tempfile.TemporaryDirectory(prefix="unit-", dir=home) as folder:
        pipe.send((job, folder))
        end = time.monotonic() + timeout
        while not pipe.poll(min(4, max(0, end - time.monotonic()))):
            if time.monotonic() >= end:
                service.post("fail", dict(lease, code="timeout"))
                note("timeout", job)
                return False
            service.post("beat", lease)
        checksum, loads, info = pipe.recv()
        if not checksum:
            service.post("fail", dict(lease, code="processing"))
            note("failed", job)
            return True
        raw = (Path(folder) / "output").read_bytes()
        if digest(raw) != checksum:
            raise OSError()
        note("computed", job, digest=checksum, loads=loads, **info)
        body = dict(lease, output=json.loads(raw), digest=checksum)
        for i in range(3):
            try:
                receipt, trace = service.post("commit", body)
                note("accepted", job, trace=trace, **receipt)
                return True
            except (OSError, http.client.HTTPException):
                note("lost-response", job)
                time.sleep(0.5)
        return False


def run(args):
    home = args.home.resolve(strict=True)
    if home.stat().st_mode & 0o077 or home != args.home or not args.name.isidentifier():
        raise PermissionError()
    with (home / "slot.lock").open("a") as slot:
        fcntl.flock(slot, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for stale in home.glob("unit-*"):
            if stale.is_dir() and not stale.is_symlink():
                shutil.rmtree(stale)
        svc = Service(home, args.name)
        count = 0
        ctx = mp.get_context("spawn")
        while not args.limit or count < args.limit:
            pipe, remote = ctx.Pipe()
            child_process = ctx.Process(target=child, args=(remote,), daemon=True)
            child_process.start()
            svc.engine_pid = child_process.pid
            remote.close()
            try:
                while not args.limit or count < args.limit:
                    job, trace = svc.post("claim", {})
                    if not job:
                        time.sleep(args.poll)
                        continue
                    note("invoke", job, trace=trace)
                    count += 1
                    if not process(svc, job, home, pipe, args.timeout):
                        break
            except (OSError, EOFError, http.client.HTTPException, Refused) as err:
                note("disconnected", error=type(err).__name__)
                time.sleep(1)
            finally:
                pipe.close()
                child_process.kill()
                child_process.join()


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("--home", type=Path, required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--timeout", type=float, default=240)
    parser.add_argument("--poll", type=float, default=0.5)
    run(parser.parse_args())
