"""Run a command so that everything it started can be stopped with it (ADR 0039).

POSIX: the command leads a new session, and its process group is killed. Windows: the
command is put in a job object before it runs its first instruction, and the job is
terminated. Only the standard library is used.

This cleans up processes. It does not restrict what a command may read, write or reach:
it is not a sandbox.
"""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

PROCESS_GROUP = "process group"
JOB_OBJECT = "job object"
# How long to wait for output after the tree was killed, in case something escaped it.
DRAIN_TIMEOUT_S = 5.0


def method() -> str:
    """How command trees are stopped on this machine."""
    return JOB_OBJECT if sys.platform == "win32" else PROCESS_GROUP


class ProcessTree:
    """One command and its descendants. `kill` may be called from any thread, at any time."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._process: subprocess.Popen[bytes] | None = None
        self._job: int | None = None
        self._killed = False

    def run(
        self,
        argv: list[str],
        cwd: Path,
        timeout_s: float,
        *,
        env: dict[str, str] | None = None,
        input_bytes: bytes | None = None,
    ) -> tuple[int | None, bytes, bytes]:
        """(exit code, stdout, stderr); the exit code is None when the command timed out."""
        process = self._start(argv, cwd, env, input_bytes is not None)
        try:
            stdout, stderr = process.communicate(input=input_bytes, timeout=timeout_s)
            return process.returncode, stdout, stderr
        except subprocess.TimeoutExpired:
            self.kill()
            return None, *_drain(process)
        except BaseException:
            self.kill()
            raise
        finally:
            self._release()

    def kill(self) -> None:
        with self._lock:
            self._killed = True
            self._kill()

    def _start(
        self, argv: list[str], cwd: Path, env: dict[str, str] | None, piped: bool
    ) -> subprocess.Popen[bytes]:
        options: dict[str, Any] = {
            "cwd": cwd,
            "stdin": subprocess.PIPE if piped else subprocess.DEVNULL,
            "env": env,
            "stdout": subprocess.PIPE,
            "stderr": subprocess.PIPE,
        }
        if sys.platform == "win32":
            # Suspended, so that nothing it starts can be born outside the job.
            options["creationflags"] = _windows.CREATE_SUSPENDED
        else:
            options["start_new_session"] = True
        process = subprocess.Popen(argv, **options)
        with self._lock:
            self._process = process
            if sys.platform == "win32":
                try:
                    self._job = _windows.put_in_job(process)
                    _windows.resume(process.pid)
                except BaseException:
                    process.kill()  # never leave a suspended process behind
                    raise
            if self._killed:  # cancelled while it was starting
                self._kill()
        return process

    def _kill(self) -> None:
        process = self._process
        if process is None:
            return
        if sys.platform == "win32":
            if self._job is None or not _windows.terminate(self._job):
                _windows.kill_tree(process.pid)
        else:
            # The group can be gone already, and macOS refuses one that only has zombies.
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(process.pid, signal.SIGKILL)
        process.kill()

    def _release(self) -> None:
        """Forget a finished command, leaving whatever it meant to leave running."""
        with self._lock:
            if sys.platform == "win32" and self._job is not None:
                _windows.close(self._job)
                self._job = None
            self._process = None


def _drain(process: subprocess.Popen[bytes]) -> tuple[bytes, bytes]:
    try:
        return process.communicate(timeout=DRAIN_TIMEOUT_S)
    except subprocess.TimeoutExpired as exc:
        return exc.stdout or b"", exc.stderr or b""


if sys.platform == "win32":
    from agentforge.agent import windows_job as _windows
