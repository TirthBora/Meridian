"""Process supervision: tree cleanup on cancel/timeout/orphans, bounds, shell safety."""

import asyncio
import os
import sys
import time
from pathlib import Path

import pytest

from meridian.adapters.process import LaunchSpec, ProcessRunner
from meridian.security import EnvSanitizer

TREE = """
import subprocess, sys, time
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
print(f"CHILD {child.pid}", flush=True)
if len(sys.argv) > 1 and sys.argv[1] == "orphan":
    sys.exit(0)
time.sleep(120)
"""


def alive(pid: int) -> bool:
    if sys.platform == "win32":
        import ctypes

        k32 = ctypes.WinDLL("kernel32")
        handle = k32.OpenProcess(0x1000, False, pid)
        if not handle:
            return False
        code = ctypes.c_ulong()
        k32.GetExitCodeProcess(handle, ctypes.byref(code))
        k32.CloseHandle(handle)
        return code.value == 259
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


class _NoJob:
    def __init__(self) -> None:
        raise OSError("job objects disabled for this test")


@pytest.fixture(params=["job", "tree-walk-only"])
def cleanup_mode(request, monkeypatch):
    """Run tree-cleanup tests with and without the Job Object, so the snapshot
    tree walk is verified on its own (it is the fallback when jobs are escaped)."""
    if request.param == "tree-walk-only":
        if sys.platform != "win32":
            pytest.skip("Windows-only mechanism")
        monkeypatch.setattr("meridian.adapters.process._WindowsJob", _NoJob)
    return request.param


@pytest.fixture
def tree_script(tmp_path) -> Path:
    path = tmp_path / "tree.py"
    path.write_text(TREE)
    return path


def _spec(*argv) -> LaunchSpec:
    return LaunchSpec([sys.executable, *map(str, argv)], EnvSanitizer().build_env(), Path.cwd())


async def _run(runner, spec, key, timeout=60.0, max_bytes=10**6, max_line=1000):
    lines: list[str] = []

    async def on_line(_stream, line):
        lines.append(line)

    task = asyncio.create_task(runner.run(spec, key=key, on_line=on_line, timeout_sec=timeout,
                                          max_bytes=max_bytes, max_line_chars=max_line))
    return task, lines


async def _child_pid(lines) -> int:
    for _ in range(200):
        for line in lines:
            if line.startswith("CHILD"):
                return int(line.split()[1])
        await asyncio.sleep(0.05)
    raise AssertionError("child never reported")


async def test_cancel_kills_process_tree_quickly(tree_script, cleanup_mode):
    runner = ProcessRunner(grace_sec=1.0)
    task, lines = await _run(runner, _spec(tree_script), "k")
    child = await _child_pid(lines)
    root = runner._active["k"].process.pid
    started = time.monotonic()
    assert await runner.cancel("k")
    outcome = await task
    assert outcome.cancelled
    assert time.monotonic() - started < 10
    await asyncio.sleep(0.2)
    assert not alive(root) and not alive(child)
    assert runner.active_keys() == []


async def test_timeout_kills_process_tree(tree_script, cleanup_mode):
    runner = ProcessRunner(grace_sec=1.0)
    task, lines = await _run(runner, _spec(tree_script), "k", timeout=2.0)
    child = await _child_pid(lines)
    outcome = await task
    assert outcome.timed_out
    await asyncio.sleep(0.2)
    assert not alive(child)


async def test_orphan_holding_pipes_is_reaped_without_waiting_for_timeout(tree_script):
    """Relies on the Job Object (see process.py docstring): an intermediate that
    exits within one tree-sample interval leaves an orphan only the job can find."""
    runner = ProcessRunner(grace_sec=1.0)
    started = time.monotonic()
    task, lines = await _run(runner, _spec(tree_script, "orphan"), "k", timeout=60.0)
    outcome = await task
    child = await _child_pid(lines)
    assert outcome.exit_code == 0 and not outcome.timed_out
    assert time.monotonic() - started < 15
    await asyncio.sleep(0.2)
    assert not alive(child)


async def test_output_is_bounded(tmp_path):
    script = tmp_path / "flood.py"
    script.write_text("import sys\nfor _ in range(5000): print('x' * 300)\nprint('y' * 100000)\n")
    runner = ProcessRunner()
    task, lines = await _run(runner, _spec(script), "k", max_bytes=20_000, max_line=100)
    outcome = await task
    assert outcome.truncated
    assert lines[-1].startswith("[meridian] output truncated")
    assert max(len(line) for line in lines) <= 100 + len(" [meridian: line truncated]")


async def test_batch_files_are_refused(tmp_path):
    runner = ProcessRunner()
    spec = LaunchSpec([str(tmp_path / "cpro.cmd"), "-p", "a & del x"], {}, tmp_path)
    task, _ = await _run(runner, spec, "k")
    outcome = await task
    assert outcome.exit_code is None and "batch files" in outcome.spawn_error


async def test_child_receives_only_the_given_env(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "C:/leak")
    script = tmp_path / "env.py"
    script.write_text("import os\nprint('LEAK' if 'CLAUDE_CONFIG_DIR' in os.environ else 'CLEAN')\n")
    runner = ProcessRunner()
    task, lines = await _run(runner, _spec(script), "k")
    await task
    assert lines == ["CLEAN"]


async def test_duplicate_key_is_rejected(tree_script):
    runner = ProcessRunner(grace_sec=1.0)
    task, lines = await _run(runner, _spec(tree_script), "same")
    await _child_pid(lines)
    second, _ = await _run(runner, _spec(tree_script), "same")
    assert "already running" in (await second).spawn_error
    await runner.cancel("same")
    await task


@pytest.mark.skipif(sys.platform != "win32", reason="Windows job objects")
async def test_child_is_contained_before_it_runs(tree_script, monkeypatch):
    """The child is created suspended, assigned to the job, then resumed."""
    import meridian.adapters.process as proc

    order: list[str] = []
    real_assign, real_resume = proc._assign_job, proc._win_resume_process

    def assign(pid):
        order.append("assign")
        return real_assign(pid)

    def resume(pid):
        order.append("resume")
        return real_resume(pid)

    monkeypatch.setattr(proc, "_assign_job", assign)
    monkeypatch.setattr(proc, "_win_resume_process", resume)
    runner = ProcessRunner(grace_sec=1.0)
    task, lines = await _run(runner, _spec(tree_script), "k")
    child = await _child_pid(lines)  # it only runs (and prints) after resume
    assert order == ["assign", "resume"]
    assert runner._active["k"].job is not None
    await runner.cancel("k")
    await task
    await asyncio.sleep(0.2)
    assert not alive(child)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows job objects")
async def test_unresumable_child_is_terminated_not_left_suspended(tree_script, monkeypatch):
    import meridian.adapters.process as proc

    monkeypatch.setattr(proc, "_win_resume_process", lambda pid: False)
    runner = ProcessRunner(grace_sec=1.0)
    task, _ = await _run(runner, _spec(tree_script), "k", timeout=20)
    outcome = await task
    assert outcome.spawn_error == "failed to resume suspended agent process"
    assert runner.active_keys() == []
