"""Live wheel-only smoke test. Both roots use disposable state."""

import json
import os
import socket
import subprocess as sp
import sys
import time
from pathlib import Path

import httpx

out = Path("/results")
py = sys.executable
cmd = [py, "-I", "-m", "wamith_engine.service"]
ui = "http://127.0.0.1:7861"
api = "http://127.0.0.1:18762"
src = Path("/samples/arabic.png")
raw = json.loads(Path("/reference/ocr/arabic.png.json").read_text())["pages"][0]
report = []


def service(action, kind, env):
    sp.run(cmd + [action, kind], env=env, check=True, timeout=115)


def exercise(home):
    env = dict(os.environ, WAMITH_HOME=str(home))
    (home / "data").mkdir(parents=True, exist_ok=True)
    if not (home / "data/fonts").exists():
        (home / "data/fonts").symlink_to(out / "state/data/fonts")
    result = {"root": home.name}
    service("start", "ui", env)
    try:
        service("start", "api", env)
        try:
            with httpx.Client(timeout=80, trust_env=False) as c:
                health = c.get(api + "/health").json()
                assert health["ready"] and c.get(ui + "/").status_code == 200
                result.update(
                    ready=True,
                    instance=health["instance"],
                    components=len(c.get(ui + "/config").json()["components"]),
                )
                assert c.get(api + "/v1/models").status_code == 401
                assert c.post(api + "/internal/stop").status_code == 403
                key = sp.check_output(
                    [
                        py,
                        "-I",
                        "-c",
                        "from web.api.configuration import issue_key;print(issue_key())",
                    ],
                    env=env,
                    text=True,
                ).strip()
                headers = {"Authorization": "Bearer " + key}
                assert c.get(api + "/v1/models", headers=headers).status_code == 200
                files = {"file": ("arabic.png", src.read_bytes(), "image/png")}
                doc = c.post(api + "/v1/extract?model=v1", files=files, headers=headers)
                assert doc.status_code == 200 and doc.headers.get("X-Request-ID")
                assert (
                    len(doc.json()) == 1
                    and doc.json()[0]["page_content"] == raw["text"]
                )
                txt = Path("/samples/plain.txt")
                res = c.put(
                    api + "/process",
                    headers={
                        **headers,
                        "X-Filename": "plain.txt",
                        "Content-Type": "text/plain",
                    },
                    content=txt.read_bytes(),
                )
                assert (
                    res.status_code == 200
                    and res.json()[0]["page_content"] == txt.read_text()
                )
                req = c.post(
                    api + "/v1/jobs",
                    files={"file": ("plain.txt", txt.read_bytes(), "text/plain")},
                    headers=headers,
                )
                assert req.status_code == 202
                for _ in range(100):
                    body = c.get(
                        api + "/v1/jobs/" + req.json()["id"], headers=headers
                    ).json()
                    if body["status"] == "completed":
                        break
                    time.sleep(0.1)
                assert body["status"] == "completed"
                sp.run(
                    [
                        py,
                        "-I",
                        "-c",
                        "from web.api.configuration import revoke_key;revoke_key()",
                    ],
                    env=env,
                    check=True,
                )
                assert c.get(api + "/v1/models", headers=headers).status_code == 401
                result.update(
                    ocr=True,
                    loader=True,
                    async_job=True,
                    revoked=True,
                    unauthorized=401,
                    control_denied=403,
                )
            folder = home / "read"
            sp.run(
                [
                    py,
                    "-I",
                    "-m",
                    "wamith_engine",
                    "recognize-page",
                    "--input",
                    str(src),
                    "--out",
                    str(folder),
                ],
                env=env,
                check=True,
            )
            assert (folder / "page.txt").read_text() == raw["text"]
            code = """from web.core.ocr_engine import convert_ocr
from web.core.history import initialize
from pathlib import Path
initialize()
for status,book in convert_ocr('/samples/arabic.png','',1,'v1','',False,'تجربة','ص {page}',whole_page=True):pass
assert book and book.source.is_relative_to(Path(__import__('os').environ['WAMITH_HOME']))
assert (book.output/'book.txt').read_text().startswith('ص 1')
assert (book.output/'searchable.pdf').stat().st_size
"""
            sp.run([py, "-I", "-c", code], env=env, check=True)
            result["export"] = True
        finally:
            service("stop", "api", env)
    finally:
        service("stop", "ui", env)
    return result


from wamith_engine.service import stop_owned, stamp

with sp.Popen([py, "-I", "-c", "import time;time.sleep(120)"]) as dummy:
    try:
        try:
            stop_owned(dict(pid=dummy.pid, start=stamp(dummy.pid), marker="not-owned"))
        except RuntimeError:
            pass
        else:
            raise AssertionError("foreign marker accepted")
        assert dummy.poll() is None
    finally:
        dummy.terminate()
with socket.socket() as listener:
    listener.bind(("127.0.0.1", 7861))
    listener.listen()
    assert sp.run(cmd + ["start", "ui"], capture_output=True).returncode != 0
    assert listener.getsockname()[1] == 7861
for name in ("state", "alternative"):
    report.append(exercise(out / name))
    (out / "live.json").write_text(json.dumps(report, indent=2))
assert report[0]["instance"] != report[1]["instance"]
print(
    "PASS owned process stop, foreign PID refusal, busy port, UI, API, jobs and export under both roots"
)
