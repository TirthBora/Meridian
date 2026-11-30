"""Bounded, cancellable subprocess supervision shared by every adapter.

Guarantees:
- ``shell=False`` semantics via ``create_subprocess_exec``; ``.cmd``/``.bat``
  targets are refused, because Windows would route them through ``cmd.exe``
  which re-parses arguments (prompt text) as shell syntax.
- The child gets exactly ``spec.env`` (built by EnvSanitizer), never os.environ.
- Output is read in chunks; lines longer than ``max_line_chars`` are cut and
  total forwarded output is capped at ``max_bytes`` (the pipe keeps draining so
  the child never blocks).
- Timeout and cancellation kill the whole process tree. On Windows two
  independent mechanisms are used (each verified alone by tests/test_process.py):
  1. Tree walk: descendants are enumerated from a Toolhelp snapshot
     (parent-PID links, creation-time checked so a reused PID is never
     mistaken for a descendant), sampled every 0.5s during the run, and all
     terminated. Alone, this reliably covers cancel and timeout of a live tree.
  2. Job Object (KILL_ON_JOB_CLOSE), terminated on kill and closed after the
     run. This is the only guard for an orphan whose intermediate parent
     exited between two tree samples. The child is created suspended and is
     resumed only after it has been assigned to the job, so it cannot spawn a
     grandchild before it is contained (previously a small assignment race).
  Known limit: processes started by Microsoft Store-packaged executables are
  placed in a package job and can escape (2), so such fast orphans may survive.
  On POSIX the child leads its own session; the process group is killed.
- When the root process exits but a leftover descendant still holds the output
  pipes, the run reaps known leftovers after a grace period and then stops
  reading, instead of hanging until the timeout.
"""

from __future__ import annotations

import asyncio
import os
import signal
import subprocess
import sys
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path

IS_WINDOWS = sys.platform == "win32"
LineHandler = Callable[[str, str], Awaitable[None]]  # (stream, line)


TRUNCATION_MARKER = " [meridian: line truncated]"


def safe_truncate(text: str, limit: int) -> str:
    """Cut ``text`` to at most ``limit`` chars without leaving a partial word.

    A plain cut can split a secret token, leaving a prefix too short for any
    redaction pattern to recognise. Cutting back to the last whitespace means a
    token is either delivered whole (and redacted) or not at all (SEC-03).
    """
    if len(text) <= limit:
        return text
    head = text[:limit]
    if head and not head[-1].isspace() and not text[limit].isspace():
        # The cut fell inside a word: drop that partial word entirely.
        last_space = max(head.rfind(ch) for ch in " \t\n\r\f\v")
        head = head[: last_space + 1] if last_space >= 0 else ""
    return head.rstrip() + TRUNCATION_MARKER


@dataclass
class LaunchSpec:
    argv: list[str]
    env: dict[str, str]
    cwd: Path


@dataclass
class RunOutcome:
    exit_code: int | None
    duration_ms: int
    timed_out: bool = False
    cancelled: bool = False
    truncated: bool = False
    spawn_error: str | None = None


class _WindowsJob:
    """Minimal Job Object wrapper: every process in the job dies with it."""

    def __init__(self) -> None:
        import ctypes
        from ctypes import wintypes

        self._ctypes = ctypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateJobObjectW.restype = wintypes.HANDLE
        k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        k32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        self._k32 = k32

        class IO_COUNTERS(ctypes.Structure):
            _fields_ = [(n, ctypes.c_ulonglong) for n in (
                "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

        class BASIC(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD)]

        class EXTENDED(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", BASIC), ("IoInfo", IO_COUNTERS),
                ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

        self.handle = k32.CreateJobObjectW(None, None)
        if not self.handle:
            raise OSError(ctypes.get_last_error(), "CreateJobObjectW failed")
        info = EXTENDED()
        info.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not k32.SetInformationJobObject(self.handle, 9, ctypes.byref(info), ctypes.sizeof(info)):
            raise OSError(ctypes.get_last_error(), "SetInformationJobObject failed")

    def assign(self, pid: int) -> bool:
        PROCESS_SET_QUOTA, PROCESS_TERMINATE = 0x0100, 0x0001
        handle = self._k32.OpenProcess(PROCESS_SET_QUOTA | PROCESS_TERMINATE, False, pid)
        if not handle:
            return False
        try:
            return bool(self._k32.AssignProcessToJobObject(self.handle, handle))
        finally:
            self._k32.CloseHandle(handle)

    def terminate(self) -> None:
        if self.handle:
            self._k32.TerminateJobObject(self.handle, 1)

    def close(self) -> None:
        if self.handle:
            self._k32.CloseHandle(self.handle)  # KILL_ON_JOB_CLOSE reaps any survivor
            self.handle = None


def _win_tree(root_pid: int, known: dict[int, int | None] | None = None) -> dict[int, int | None]:
    """{pid: creation_time} for root_pid, its live descendants, and live descendants
    of any previously ``known`` member (whose own parent may already have exited).
    Ordered deepest-first with the root last. Windows only."""
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    k32.CloseHandle.argtypes = [wintypes.HANDLE]

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long),
            ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_wchar * 260)]

    k32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    k32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]

    def created(pid: int) -> int | None:
        h = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return None
        try:
            c, e, kt, ut = (wintypes.FILETIME() for _ in range(4))
            if not k32.GetProcessTimes(h, ctypes.byref(c), ctypes.byref(e), ctypes.byref(kt), ctypes.byref(ut)):
                return None
            return (c.dwHighDateTime << 32) | c.dwLowDateTime
        finally:
            k32.CloseHandle(h)

    snap = k32.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    if not snap or snap == wintypes.HANDLE(-1).value:
        return {root_pid: None}
    children: dict[int, list[int]] = {}
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(entry)
        ok = k32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            children.setdefault(entry.th32ParentProcessID, []).append(entry.th32ProcessID)
            ok = k32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        k32.CloseHandle(snap)

    order: list[tuple[int, int | None]] = []
    root_created = created(root_pid)
    stack = [(root_pid, root_created)]
    seen = {root_pid}
    for pid, pid_created in (known or {}).items():
        now = created(pid)
        # Still the same process (not a reused PID)?
        if pid not in seen and now is not None and (pid_created is None or now == pid_created):
            seen.add(pid)
            order.append((pid, now))
            stack.append((pid, now))
    while stack:
        pid, pid_created = stack.pop()
        for child in children.get(pid, []):
            if child in seen or child == 0:
                continue
            child_created = created(child)
            # A child cannot predate its parent; if it does, the PID was reused.
            if pid_created is not None and child_created is not None and child_created < pid_created:
                continue
            seen.add(child)
            order.append((child, child_created))
            stack.append((child, child_created))
    result = dict(reversed(order))
    result[root_pid] = root_created
    return result


def _win_terminate(pids: list[int]) -> None:
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    for pid in pids:
        h = k32.OpenProcess(0x0001, False, pid)  # PROCESS_TERMINATE
        if h:
            k32.TerminateProcess(h, 1)
            k32.CloseHandle(h)


CREATE_SUSPENDED = 0x00000004


def _assign_job(pid: int) -> "_WindowsJob | None":
    """Create a kill-on-close job and put the (still suspended) child in it."""
    try:
        job = _WindowsJob()
    except OSError:
        return None
    if job.assign(pid):
        return job
    job.close()
    return None


def _win_resume_process(pid: int) -> bool:
    """Resume every thread of a process created with CREATE_SUSPENDED.

    Returns True if at least one thread was resumed. (Python's subprocess does
    not expose the primary thread handle, so threads are found via a Toolhelp
    thread snapshot filtered by owner PID.)
    """
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k32.OpenThread.restype = wintypes.HANDLE
    k32.OpenThread.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.ResumeThread.argtypes = [wintypes.HANDLE]
    k32.ResumeThread.restype = wintypes.DWORD
    k32.CloseHandle.argtypes = [wintypes.HANDLE]

    class THREADENTRY32(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                    ("th32ThreadID", wintypes.DWORD), ("th32OwnerProcessID", wintypes.DWORD),
                    ("tpBasePri", ctypes.c_long), ("tpDeltaPri", ctypes.c_long), ("dwFlags", wintypes.DWORD)]

    k32.Thread32First.argtypes = [wintypes.HANDLE, ctypes.POINTER(THREADENTRY32)]
    k32.Thread32Next.argtypes = [wintypes.HANDLE, ctypes.POINTER(THREADENTRY32)]
    snap = k32.CreateToolhelp32Snapshot(0x4, 0)  # TH32CS_SNAPTHREAD
    if not snap or snap == wintypes.HANDLE(-1).value:
        return False
    resumed = 0
    try:
        entry = THREADENTRY32()
        entry.dwSize = ctypes.sizeof(entry)
        ok = k32.Thread32First(snap, ctypes.byref(entry))
        while ok:
            if entry.th32OwnerProcessID == pid:
                handle = k32.OpenThread(0x0002, False, entry.th32ThreadID)  # THREAD_SUSPEND_RESUME
                if handle:
                    if k32.ResumeThread(handle) != 0xFFFFFFFF:
                        resumed += 1
                    k32.CloseHandle(handle)
            ok = k32.Thread32Next(snap, ctypes.byref(entry))
    finally:
        k32.CloseHandle(snap)
    return resumed > 0


@dataclass
class _Active:
    process: asyncio.subprocess.Process
    job: _WindowsJob | None
    cancelled: bool = False
    seen: dict[int, int | None] = field(default_factory=dict)  # descendant pid -> created


class ProcessRunner:
    def __init__(self, grace_sec: float = 3.0) -> None:
        self.grace_sec = grace_sec
        self._active: dict[str, _Active] = {}

    def active_keys(self) -> list[str]:
        return list(self._active)

    @staticmethod
    def check_executable(argv0: str) -> None:
        if Path(argv0).suffix.lower() in {".cmd", ".bat"}:
            raise ValueError(
                f"refusing to launch {Path(argv0).name}: batch files run through cmd.exe, "
                "which re-parses arguments; resolve the real executable instead"
            )

    async def run(
        self,
        spec: LaunchSpec,
        *,
        key: str,
        on_line: LineHandler,
        timeout_sec: float,
        max_bytes: int,
        max_line_chars: int,
        on_spawn: Callable[[int], None] | None = None,
    ) -> RunOutcome:
        started = time.monotonic()
        elapsed = lambda: int((time.monotonic() - started) * 1000)  # noqa: E731
        if key in self._active:
            return RunOutcome(None, elapsed(), spawn_error=f"execution key already running: {key}")
        try:
            self.check_executable(spec.argv[0])
            if not spec.cwd.is_dir():
                raise FileNotFoundError(f"working directory does not exist: {spec.cwd.name}")
            kwargs: dict = {}
            if IS_WINDOWS:
                # CREATE_SUSPENDED: the child runs no code until it is in our Job
                # Object (closes the assignment race, see _resume_after_job).
                kwargs["creationflags"] = (
                    subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW | CREATE_SUSPENDED
                )
            else:
                kwargs["start_new_session"] = True
            process = await asyncio.create_subprocess_exec(
                *spec.argv,
                cwd=str(spec.cwd),
                env=spec.env,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                **kwargs,
            )
        except (OSError, ValueError) as exc:
            return RunOutcome(None, elapsed(), spawn_error=f"failed to start {Path(spec.argv[0]).name}: {exc}")

        job: _WindowsJob | None = None
        if IS_WINDOWS:
            job = _assign_job(process.pid)
            if not await asyncio.to_thread(_win_resume_process, process.pid):
                # A suspended child that cannot be resumed must not linger.
                await asyncio.to_thread(_win_terminate, [process.pid])
                if job is not None:
                    job.close()
                transport = getattr(process, "_transport", None)
                if transport is not None:
                    transport.close()
                return RunOutcome(None, elapsed(), spawn_error="failed to resume suspended agent process")
        active = _Active(process=process, job=job)
        self._active[key] = active
        if on_spawn is not None:
            try:
                on_spawn(process.pid)
            except Exception:
                pass

        budget = {"bytes": 0, "truncated": False}

        async def pump(stream: asyncio.StreamReader, name: str) -> None:
            pending = b""
            discarding = False  # inside an over-long line whose head was already delivered
            while True:
                chunk = await stream.read(65536)
                if not chunk:
                    break
                pending += chunk
                while b"\n" in pending:
                    raw, pending = pending.split(b"\n", 1)
                    if discarding:
                        discarding = False  # the rest of the runaway line ends here
                        continue
                    await deliver(raw, name)
                if len(pending) > max_line_chars * 4:  # runaway line with no newline
                    if not discarding:
                        await deliver(pending, name)  # delivers a safely truncated head
                    # Drop the remainder up to the next newline rather than starting a
                    # new "line" mid-token (which could expose the tail of a secret).
                    discarding = True
                    pending = b""
            if pending and not discarding:
                await deliver(pending, name)

        async def deliver(raw: bytes, name: str) -> None:
            if budget["truncated"]:
                return
            budget["bytes"] += len(raw) + 1
            if budget["bytes"] > max_bytes:
                budget["truncated"] = True
                await on_line(name, f"[meridian] output truncated after {max_bytes} bytes")
                return
            text = raw.decode("utf-8", errors="replace").rstrip("\r")
            if len(text) > max_line_chars:
                text = safe_truncate(text, max_line_chars)
            await on_line(name, text)

        timed_out = False
        assert process.stdout is not None and process.stderr is not None
        pumps = asyncio.ensure_future(
            asyncio.gather(pump(process.stdout, "stdout"), pump(process.stderr, "stderr"))
        )
        pumps.add_done_callback(lambda f: f.cancelled() or f.exception())
        deadline = time.monotonic() + timeout_sec
        next_track = 0.0
        try:
            # On Windows, process.wait() does not return until every pipe closes, so
            # a leftover grandchild would mask root exit. Poll returncode instead.
            while process.returncode is None and not pumps.done():
                now = time.monotonic()
                if now >= deadline:
                    timed_out = True
                    await self._kill(active)
                    break
                if IS_WINDOWS and now >= next_track:
                    next_track = now + 0.5
                    tree = await asyncio.to_thread(_win_tree, process.pid, active.seen)
                    tree.pop(process.pid, None)
                    active.seen.update(tree)
                await asyncio.wait({pumps}, timeout=min(0.1, max(deadline - now, 0.01)))
            if process.returncode is None:
                try:
                    await asyncio.wait_for(process.wait(), timeout=self.grace_sec)
                except asyncio.TimeoutError:
                    await self._kill(active)
            # Root has exited. Let the pipes drain; if a leftover descendant keeps
            # them open, reap the leftovers rather than hang until timeout.
            try:
                await asyncio.wait_for(asyncio.shield(pumps), timeout=self.grace_sec)
            except asyncio.TimeoutError:
                await self._kill_leftovers(active)
                try:
                    await asyncio.wait_for(asyncio.shield(pumps), timeout=self.grace_sec)
                except asyncio.TimeoutError:
                    pumps.cancel()
        except asyncio.CancelledError:
            await self._kill(active)
            pumps.cancel()
            raise
        finally:
            if IS_WINDOWS and active.seen:
                await self._kill_leftovers(active)  # never leave descendants behind
            if job is not None:
                job.close()
            transport = getattr(process, "_transport", None)
            if transport is not None:
                transport.close()
            self._active.pop(key, None)

        return RunOutcome(
            exit_code=process.returncode,
            duration_ms=elapsed(),
            timed_out=timed_out,
            cancelled=active.cancelled,
            truncated=budget["truncated"],
        )

    async def cancel(self, key: str) -> bool:
        active = self._active.get(key)
        if active is None or active.process.returncode is not None:
            return False
        active.cancelled = True
        await self._kill(active)
        return True

    async def _kill_leftovers(self, active: _Active) -> None:
        """Root already exited; terminate any descendants still alive."""
        if IS_WINDOWS:
            tree = await asyncio.to_thread(_win_tree, active.process.pid, active.seen)
            tree.pop(active.process.pid, None)
            await asyncio.to_thread(_win_terminate, list(tree))
            if active.job is not None:
                active.job.terminate()
        else:
            try:
                os.killpg(active.process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

    async def _kill(self, active: _Active) -> None:
        process = active.process
        if IS_WINDOWS:
            # Snapshot the tree while the root is still alive, then kill it all.
            tree = await asyncio.to_thread(_win_tree, process.pid, active.seen)
            await asyncio.to_thread(_win_terminate, list(tree))
            if active.job is not None:
                active.job.terminate()
        else:
            try:
                os.killpg(process.pid, signal.SIGTERM)
                try:
                    await asyncio.wait_for(process.wait(), timeout=self.grace_sec)
                except asyncio.TimeoutError:
                    os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        try:
            await asyncio.wait_for(process.wait(), timeout=self.grace_sec + 5)
        except asyncio.TimeoutError:
            pass

    def get_pid(self, key: str) -> int | None:
        active = self._active.get(key)
        return active.process.pid if active and active.process else None

    def is_running(self, key: str) -> bool:
        active = self._active.get(key)
        return active is not None and active.process.returncode is None

