"""Subprocess execution manager with Windows process group support and stream redirection."""

from __future__ import annotations

import asyncio
import os
import platform
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from meridian.adapters.base import ExecutionResult, StreamCallback, TokenUsageEstimate

IS_WINDOWS = platform.system() == "Windows"


class ProcessManager:
    """Manages spawning, streaming, and terminating agent CLI subprocesses."""

    def __init__(self):
        self._active_processes: Dict[str, subprocess.Popen] = {}

    def get_clean_env(self, extra_env: Optional[Dict[str, str]] = None) -> Dict[str, str]:
        """Construct sanitized environment containing only essential system variables."""
        allowed_vars = [
            "PATH",
            "SYSTEMROOT",
            "WINDIR",
            "TEMP",
            "TMP",
            "USERPROFILE",
            "HOME",
            "APPDATA",
            "LOCALAPPDATA",
            "COMSPEC",
            "PATHEXT",
            "LANG",
            "LC_ALL",
            "TERM",
        ]
        clean: Dict[str, str] = {}
        for var in allowed_vars:
            val = os.environ.get(var)
            if val is not None:
                clean[var] = val

        # Python unbuffered stdout
        clean["PYTHONUNBUFFERED"] = "1"

        if extra_env:
            for k, v in extra_env.items():
                # Disallow leaking host tokens or secrets
                if not any(secret in k.upper() for secret in ["TOKEN", "SECRET", "PASSWORD", "KEY"]):
                    clean[k] = v

        return clean

    async def run_process(
        self,
        cmd: List[str],
        cwd: Path,
        execution_key: Optional[str] = None,
        stream_callback: Optional[StreamCallback] = None,
        timeout_sec: int = 300,
        extra_env: Optional[Dict[str, str]] = None,
    ) -> ExecutionResult:
        """Spawn subprocess, stream output asynchronously, and return execution outcome."""
        start_time = time.monotonic()
        env = self.get_clean_env(extra_env)

        creationflags = 0
        if IS_WINDOWS:
            # CREATE_NEW_PROCESS_GROUP allows signaling and process tree management
            creationflags = subprocess.CREATE_NEW_PROCESS_GROUP

        try:
            process = subprocess.Popen(
                cmd,
                cwd=str(cwd),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                shell=False,
                env=env,
                creationflags=creationflags,
            )
        except FileNotFoundError as err:
            duration = (time.monotonic() - start_time) * 1000
            return ExecutionResult(
                success=False,
                output="",
                exit_code=127,
                duration_ms=duration,
                error_message=f"Executable not found: {cmd[0]} ({err})",
            )
        except Exception as err:
            duration = (time.monotonic() - start_time) * 1000
            return ExecutionResult(
                success=False,
                output="",
                exit_code=1,
                duration_ms=duration,
                error_message=f"Failed to spawn process: {err}",
            )

        if execution_key:
            self._active_processes[execution_key] = process

        output_lines: List[str] = []
        error_lines: List[str] = []

        async def read_stream(stream, is_stderr: bool):
            loop = asyncio.get_running_loop()
            while True:
                line = await loop.run_in_executor(None, stream.readline)
                if not line:
                    break
                stripped = line.rstrip("\r\n")
                if is_stderr:
                    error_lines.append(stripped)
                else:
                    output_lines.append(stripped)

                if stream_callback:
                    try:
                        stream_callback(stripped, is_stderr)
                    except Exception:
                        pass

        try:
            await asyncio.wait_for(
                asyncio.gather(
                    read_stream(process.stdout, is_stderr=False),
                    read_stream(process.stderr, is_stderr=True),
                ),
                timeout=timeout_sec,
            )
            process.wait()
        except asyncio.TimeoutError:
            self.kill_process(process)
            duration = (time.monotonic() - start_time) * 1000
            return ExecutionResult(
                success=False,
                output="\n".join(output_lines),
                exit_code=-1,
                duration_ms=duration,
                error_message=f"Process timed out after {timeout_sec} seconds",
            )
        finally:
            if execution_key and execution_key in self._active_processes:
                del self._active_processes[execution_key]

        duration = (time.monotonic() - start_time) * 1000
        full_output = "\n".join(output_lines)
        exit_code = process.returncode

        return ExecutionResult(
            success=(exit_code == 0),
            output=full_output,
            exit_code=exit_code,
            duration_ms=duration,
            error_message="\n".join(error_lines) if exit_code != 0 else None,
        )

    def kill_process(self, process: subprocess.Popen) -> None:
        """Safely terminate a process and its child tree."""
        try:
            if IS_WINDOWS:
                # Force kill process tree on Windows
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(process.pid)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                )
            else:
                process.terminate()
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    process.kill()
        except Exception:
            pass

    def cancel_active(self, execution_key: str) -> bool:
        """Cancel an in-flight process by execution key."""
        process = self._active_processes.get(execution_key)
        if process and process.poll() is None:
            self.kill_process(process)
            return True
        return False
