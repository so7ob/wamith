"""One cancellable foreground job, including commands with multiple stages."""

import codecs
import contextlib
import os
import re
import signal
import subprocess
import threading
import time

from web.config import PYTHON, ROOT_DIR

from .history import Operation, job_progress


def script_command(relative: str, *args) -> list[str]:
    return [PYTHON, "-u", str(ROOT_DIR / relative), *(str(arg) for arg in args)]


def worker_command(*args) -> list[str]:
    return [PYTHON, "-u", "-m", "web.core.ocr_engine", *(str(arg) for arg in args)]


class ProcessManager:
    """A cancellable process-tree slot shared by all local studio operations."""

    _lock = threading.Lock()
    _active = None

    def __init__(self, kind=None, detail=""):
        self.record = Operation(kind, detail) if kind else None
        self.process: subprocess.Popen | None = None
        self.stopped = False
        self.log = ""
        self.progress = None
        self._page_buffer = ""
        self._resource = None

    def __enter__(self):
        with self._lock:
            if ProcessManager._active is not None:
                raise ValueError("هناك عملية جارية. انتظر انتهاءها أو اضغط زر الإيقاف.")
            from filelock import Timeout

            from web.api.configuration import resource_lock

            self._resource = resource_lock()
            try:
                self._resource.acquire()
            except Timeout as exc:
                raise ValueError("هناك عملية جارية في خدمة ورقة. انتظر انتهاءها.") from exc
            try:
                if self.record:
                    self.record.start()
            except BaseException:
                self._resource.release()
                raise
            ProcessManager._active = self
        return self

    def __exit__(self, *exc):
        try:
            if self.process is not None and self.process.poll() is None:
                self._kill(self.process)
            if self.record:
                self.record.finish(exc[1], self.stopped or isinstance(exc[1], (InterruptedError, GeneratorExit)))
        finally:
            with self._lock:
                self._resource.release()
                ProcessManager._active = None

    @staticmethod
    def _kill(process: subprocess.Popen) -> None:
        if process.poll() is not None:
            return
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW,
                check=False,
            )
        else:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
        if process.poll() is None:
            process.kill()

    @classmethod
    def stop(cls, operation=None) -> str:
        with cls._lock:
            job = cls._active
            if job is None:
                return "لا توجد عملية جارية."
            if operation is not None and (not job.record or job.record.id != operation):
                return "المهمة المحددة ليست العملية الجارية."
            job.stopped = True
            if job.process is not None:
                job._kill(job.process)
        return "تم إرسال أمر إيقاف العملية وعملياتها الفرعية."

    def append(self, message: str) -> str:
        if self.record:
            self.record.write(message)
        self.log = (self.log + message)[-90_000:]
        if self.progress and self.record and self.record.id:
            self._page_buffer = (self._page_buffer + message)[-2048:]
            matches = list(re.finditer(r"page (\d+): ([^\n\r]+)", self._page_buffer))
            if matches:
                match = matches[-1]
                completed = int(match[1])
                if completed > self.progress.get("completed", 0):
                    self.progress["completed"] = completed
                    job_progress(self.record.id, **self.progress, current=match[2].strip())
        return self.log

    def run(self, command: list[str]):
        """Stream UTF-8 stdout and stderr. Hold the slot across successive commands."""
        if self.stopped:
            raise InterruptedError("أوقفت العملية.")
        yield self.append("\n> " + subprocess.list2cmdline(command) + "\n\n")
        env = os.environ.copy()
        env.update(PYTHONUTF8="1", PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
        if (ROOT_DIR / "src/waraqa").is_dir():
            env["PYTHONPATH"] = os.pathsep.join((str(ROOT_DIR / "src"), str(ROOT_DIR)))
        kwargs = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {"start_new_session": True}
        with self._lock:
            if self.stopped:
                raise InterruptedError("أوقفت العملية.")
            self.process = subprocess.Popen(
                command,
                cwd=ROOT_DIR,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                bufsize=0,
                shell=False,
                **kwargs,
            )
        process = self.process
        last_update = 0.0
        try:
            assert process.stdout is not None
            decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
            while chunk := process.stdout.read(8192):
                if self.stopped:
                    break
                text = decoder.decode(chunk)
                self.append(text.replace("\r\n", "\n").replace("\r", "\n"))
                now = time.monotonic()
                if now - last_update >= 0.18:
                    last_update = now
                    yield self.log
            self.append(decoder.decode(b"", final=True))
            code = process.wait()
        finally:
            if process.poll() is None:
                self._kill(process)
                process.wait()
            if process.stdout is not None:
                process.stdout.close()
            with self._lock:
                self.process = None
        if self.stopped:
            raise InterruptedError("أوقفت العملية.")
        if code:
            yield self.log
            raise RuntimeError(f"انتهت العملية برمز الخطأ {code}.")
        yield self.append("\n✓ اكتمل الأمر بنجاح.\n")


def run_task(command_builder, *args, kind="تجهيز البيانات", output=""):
    """Common generator for the training terminal."""
    job = ProcessManager(kind)
    job.record.output = output
    try:
        with job:
            yield from job.run(command_builder(*args))
    except Exception as exc:
        yield job.append(f"\n⚠ {exc}\n")


def stop_current_process() -> str:
    return ProcessManager.stop()
