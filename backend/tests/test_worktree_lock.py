"""Cross-process worktree exclusion: one agent run per worktree across processes."""

import asyncio
import subprocess
import sys
import textwrap

from meridian.adapters.workspace import WorktreeLock, lock_path_for
from tests.conftest import FakeClaudePro, make_fake


async def test_second_run_in_same_worktree_is_refused_while_first_runs(settings):
    first, second = make_fake(FakeClaudePro, settings), make_fake(FakeClaudePro, settings)
    running = asyncio.create_task(first.execute("[[SLEEP]]", execution_key="a"))
    await asyncio.sleep(1.0)
    blocked = await second.execute("hello", execution_key="b")
    assert not blocked.success and "worktree is busy" in blocked.error_message
    await first.cancel("a")
    await running
    assert (await second.execute("hello", execution_key="c")).success  # free again


async def test_lock_held_by_another_os_process_blocks_the_run(settings):
    adapter = make_fake(FakeClaudePro, settings)
    lock_file = await lock_path_for(adapter.workspace, use_git=False, fallback_dir=settings.home / "locks")
    holder = subprocess.Popen(
        [sys.executable, "-c", textwrap.dedent(f"""
            import sys, time
            from meridian.adapters.workspace import WorktreeLock
            from pathlib import Path
            lock = WorktreeLock(Path(r"{lock_file}")); lock.acquire()
            print("held", flush=True); time.sleep(60)
        """)],
        stdout=subprocess.PIPE, text=True,
    )
    try:
        assert holder.stdout.readline().strip() == "held"
        result = await adapter.execute("hello", execution_key="k")
        assert not result.success and "another Meridian process" in result.error_message
    finally:
        holder.kill()
        holder.wait()
    assert (await adapter.execute("hello", execution_key="k2")).success  # OS released it


async def test_git_mode_keeps_the_lock_outside_the_working_tree(settings, tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "agent/claude-backend-orchestration", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "-c", "user.email=t@t", "-c", "user.name=t",
                    "commit", "-q", "--allow-empty", "-m", "init"], check=True)
    settings.validate_workspaces = True
    adapter = make_fake(FakeClaudePro, settings)
    adapter.workspace = repo
    lock_file = await lock_path_for(repo, use_git=True, fallback_dir=settings.home)
    assert lock_file.parent.name == ".git" and lock_file.name == "meridian-agent.lock"
    assert (await adapter.execute("hello", execution_key="k")).success
    status = subprocess.run(["git", "-C", str(repo), "status", "--porcelain"], capture_output=True, text=True)
    assert status.stdout == ""  # the lock never dirties the checkout


def test_lock_is_reentrant_safe_to_release(tmp_path):
    lock = WorktreeLock(tmp_path / "x.lock")
    lock.acquire()
    lock.release()
    lock.release()  # idempotent
    lock.acquire()
    lock.release()
