"""The few Windows calls needed to hold a command in a job object (ADR 0039).

Imported on Windows only.
"""

from __future__ import annotations

import ctypes
import logging
import subprocess
from ctypes import wintypes

logger = logging.getLogger(__name__)

CREATE_SUSPENDED = 0x00000004
_TH32CS_SNAPTHREAD = 0x00000004
_THREAD_SUSPEND_RESUME = 0x0002
_INVALID_HANDLE = ctypes.c_void_p(-1).value

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)


class _ThreadEntry(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ThreadID", wintypes.DWORD),
        ("th32OwnerProcessID", wintypes.DWORD),
        ("tpBasePri", wintypes.LONG),
        ("tpDeltaPri", wintypes.LONG),
        ("dwFlags", wintypes.DWORD),
    ]


def _declare(name: str, result: type, *arguments: type) -> None:
    function = getattr(_kernel32, name)
    function.restype = result
    function.argtypes = list(arguments)


_declare("CreateJobObjectW", wintypes.HANDLE, ctypes.c_void_p, wintypes.LPCWSTR)
_declare("AssignProcessToJobObject", wintypes.BOOL, wintypes.HANDLE, wintypes.HANDLE)
_declare("TerminateJobObject", wintypes.BOOL, wintypes.HANDLE, wintypes.UINT)
_declare("CloseHandle", wintypes.BOOL, wintypes.HANDLE)
_declare("CreateToolhelp32Snapshot", wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD)
_declare("Thread32First", wintypes.BOOL, wintypes.HANDLE, ctypes.POINTER(_ThreadEntry))
_declare("Thread32Next", wintypes.BOOL, wintypes.HANDLE, ctypes.POINTER(_ThreadEntry))
_declare("OpenThread", wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
_declare("ResumeThread", wintypes.DWORD, wintypes.HANDLE)


def put_in_job(process: subprocess.Popen[bytes]) -> int | None:
    """A new job holding the process, or None when Windows refuses."""
    job = _kernel32.CreateJobObjectW(None, None)
    handle = int(process._handle)  # type: ignore[attr-defined]
    if job and _kernel32.AssignProcessToJobObject(job, handle):
        return job
    logger.warning("No job object for a command (error %s)", ctypes.get_last_error())
    if job:
        _kernel32.CloseHandle(job)
    return None


def resume(pid: int) -> None:
    """Start a process created suspended. Popen doesn't keep its thread handle."""
    snapshot = _kernel32.CreateToolhelp32Snapshot(_TH32CS_SNAPTHREAD, 0)
    if snapshot == _INVALID_HANDLE:
        raise OSError(ctypes.get_last_error(), "Windows would not list its threads")
    try:
        entry = _ThreadEntry()
        entry.dwSize = ctypes.sizeof(entry)
        found = _kernel32.Thread32First(snapshot, ctypes.byref(entry))
        while found:
            if entry.th32OwnerProcessID == pid:
                thread = _kernel32.OpenThread(_THREAD_SUSPEND_RESUME, False, entry.th32ThreadID)
                if thread:
                    _kernel32.ResumeThread(thread)
                    _kernel32.CloseHandle(thread)
            found = _kernel32.Thread32Next(snapshot, ctypes.byref(entry))
    finally:
        _kernel32.CloseHandle(snapshot)


def terminate(job: int) -> bool:
    return bool(_kernel32.TerminateJobObject(job, 1))


def close(job: int) -> None:
    _kernel32.CloseHandle(job)


def kill_tree(pid: int) -> None:
    """The fallback without a job: follows parent links, so orphans can be missed."""
    subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True, check=False)
