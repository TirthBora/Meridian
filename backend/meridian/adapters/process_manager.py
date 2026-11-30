"""AgentProcessManager: Tracks real-time process state, PIDs, terminal output,
and dedicated window launching for the three independent CLI agents.
"""

from __future__ import annotations

import asyncio
import subprocess
import sys
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from meridian.adapters.base import AgentEvent
from meridian.adapters.registry import AdapterRegistry
from meridian.config import MeridianSettings, display_path
from meridian.db.seed import DEFINITIONS_BY_ID, worktree_for
from meridian.schemas.agents import AgentPanelState
from meridian.schemas.enums import AgentId

REPO_ROOT = Path(__file__).resolve().parents[3]
TERMINAL_SCRIPT = REPO_ROOT / "scripts" / "launch-agent-terminal.ps1"
PAUSED_ACTIVITY = "PAUSED / QUOTA_UNAVAILABLE (ready for manual reactivation)"


class AgentProcessManager:
    """Central supervisor managing the 3 independent running CLI agent processes."""

    def __init__(self, settings: MeridianSettings, registry: AdapterRegistry) -> None:
        self.settings = settings
        self.registry = registry

        # In-memory live states for each agent
        self._states: dict[AgentId, dict[str, Any]] = {}
        self._sessions: dict[AgentId, str | None] = {agent_id: None for agent_id in AgentId}
        self._logs: dict[AgentId, deque[dict[str, str]]] = {
            agent_id: deque(maxlen=300) for agent_id in AgentId
        }
        self._active_keys: dict[AgentId, str | None] = {agent_id: None for agent_id in AgentId}
        self._active_tasks: dict[AgentId, asyncio.Task[Any] | None] = {
            agent_id: None for agent_id in AgentId
        }
        self._subscribers: set[asyncio.Queue[dict[str, Any]]] = set()

        self._init_states()

    def _init_states(self) -> None:
        # Account labels come from local settings (MERIDIAN_*_ACCOUNT_LABEL); no
        # personal identifiers are hard-coded in the repository.
        account_map = {
            AgentId.CLAUDE: self.settings.cpro_account_label or "Claude Pro subscription (cpro profile)",
            AgentId.GEMINI: self.settings.gemini_account_label or "Vertex AI via local LiteLLM (claude profile)",
            AgentId.ANTIGRAVITY: self.settings.agy_account_label or "Antigravity CLI profile",
        }
        config_map = {
            AgentId.CLAUDE: display_path(Path(self.settings.cpro_config_dir)),
            AgentId.GEMINI: "~/.claude (Claude Code default profile)",
            AgentId.ANTIGRAVITY: "Antigravity's own login",
        }

        for agent_id, defn in DEFINITIONS_BY_ID.items():
            wt = worktree_for(defn, self.settings)
            is_antigravity_paused = self.settings.is_paused(agent_id)
            self._states[agent_id] = {
                "agent_id": agent_id.value,
                "name": defn.name,
                "cli_command": defn.cli_command,
                "provider": self.registry.get(agent_id).provider,
                "account": account_map.get(agent_id, "Standard"),
                "config_dir": config_map.get(agent_id),
                "worktree_path": display_path(wt),
                "branch": defn.branch,
                "status": "paused" if is_antigravity_paused else "idle",
                "pid": None,
                "active_task_id": None,
                "active_task_title": None,
                "active_mode": None,
                "current_activity": PAUSED_ACTIVITY if is_antigravity_paused else "Idle — Ready for instructions",
                "last_error": None,
                "last_probed_at": None,
            }

    @staticmethod
    def resolve_agent_id(agent_id: AgentId | str) -> AgentId:
        """Resolves an agent ID or CLI alias ('cpro', 'agy', 'gemini') to canonical AgentId."""
        if isinstance(agent_id, AgentId):
            return agent_id
        s = str(agent_id).lower().strip()
        if s in ("cpro", "claude_pro", "claude-pro"):
            return AgentId.CLAUDE
        if s in ("gemini", "gemini-claude", "gemini_backed"):
            return AgentId.GEMINI
        if s in ("agy", "antigravity"):
            return AgentId.ANTIGRAVITY
        if s == "claude":
            return AgentId.CLAUDE
        return AgentId(s)

    def get_panel_states(self) -> list[AgentPanelState]:
        states: list[AgentPanelState] = []
        for agent_id in (AgentId.CLAUDE, AgentId.GEMINI, AgentId.ANTIGRAVITY):
            data = dict(self._states[agent_id])
            data["recent_logs"] = list(self._logs[agent_id])
            if self.settings.is_paused(agent_id):
                data["paused"] = True
                data["paused_reason"] = self.settings.paused_reason
                data["status"] = "paused"
            states.append(AgentPanelState(**data))
        return states

    def get_panel_state(self, agent_id: AgentId | str) -> AgentPanelState:
        aid = self.resolve_agent_id(agent_id)
        data = dict(self._states[aid])
        data["recent_logs"] = list(self._logs[aid])
        if self.settings.is_paused(aid):
            data["paused"] = True
            data["paused_reason"] = self.settings.paused_reason
            data["status"] = "paused"
        return AgentPanelState(**data)

    def append_log(
        self, agent_id: AgentId | str, stream: str, text: str, timestamp: str | None = None
    ) -> None:
        aid = self.resolve_agent_id(agent_id)
        ts = timestamp or datetime.now(timezone.utc).isoformat()
        entry = {"stream": stream, "text": text, "timestamp": ts}
        self._logs[aid].append(entry)

        frame = {
            "type": "terminal_log",
            "agent_id": aid.value,
            "stream": stream,
            "text": text,
            "timestamp": ts,
            "pid": self._states[aid].get("pid"),
        }
        self._broadcast(frame)

    def on_agent_start(
        self,
        agent_id: AgentId | str,
        execution_key: str,
        task_id: str | None = None,
        task_title: str | None = None,
        mode: str | None = None,
    ) -> None:
        aid = self.resolve_agent_id(agent_id)
        self._active_keys[aid] = execution_key
        st = self._states[aid]
        st["status"] = "running"
        st["active_task_id"] = task_id
        st["active_task_title"] = task_title
        st["active_mode"] = mode
        st["current_activity"] = "Dispatching CLI command..."
        st["last_error"] = None

        self.append_log(
            aid,
            "system",
            f"=== Process initiated: {st['cli_command']} [Task: {task_title or task_id or 'direct'}] ===",
        )
        self._broadcast_panel_update()

    def on_agent_spawn(self, agent_id: AgentId | str, pid: int) -> None:
        aid = self.resolve_agent_id(agent_id)
        st = self._states[aid]
        st["pid"] = pid
        st["status"] = "running"
        st["current_activity"] = f"Executing process (PID {pid})..."

        self.append_log(aid, "system", f"Process running on OS: PID {pid}")
        self._broadcast_panel_update()

    def on_agent_activity(self, agent_id: AgentId | str, activity: str) -> None:
        aid = self.resolve_agent_id(agent_id)
        self._states[aid]["current_activity"] = activity
        self._broadcast_panel_update()

    def on_agent_finish(
        self, agent_id: AgentId | str, success: bool, session_id: str | None = None, error_message: str | None = None
    ) -> None:
        aid = self.resolve_agent_id(agent_id)
        st = self._states[aid]
        prev_pid = st.get("pid")
        st["pid"] = None
        if session_id:
            self._sessions[aid] = session_id
            st["session_id"] = session_id
        st["status"] = "idle" if success else "error"
        st["current_activity"] = "Completed successfully" if success else "Execution encountered error"
        st["last_error"] = error_message if not success else None
        self._active_keys[aid] = None

        status_text = "completed successfully" if success else f"failed: {error_message}"
        self.append_log(aid, "system", f"=== Process (PID {prev_pid}) {status_text} ===")
        self._broadcast_panel_update()

    async def stop_agent(self, agent_id: AgentId | str) -> bool:
        """Kills any active process tree for the specified agent."""
        aid = self.resolve_agent_id(agent_id)
        key = self._active_keys.get(aid)
        adapter = self.registry.get(aid)

        cancelled = False
        if key:
            cancelled = await adapter.cancel(key)

        task = self._active_tasks.get(aid)
        if task and not task.done():
            task.cancel()
            cancelled = True

        st = self._states[aid]
        prev_pid = st.get("pid")
        st["pid"] = None
        st["status"] = "stopped"
        st["current_activity"] = "Stopped by user"
        self._active_keys[aid] = None

        self.append_log(aid, "system", f"=== Agent process (PID {prev_pid}) stopped by user ===")
        self._broadcast_panel_update()
        return cancelled

    async def restart_agent(self, agent_id: AgentId | str) -> bool:
        """Stops the agent if running and resets its status to idle/ready."""
        await self.stop_agent(agent_id)
        aid = self.resolve_agent_id(agent_id)
        self._sessions[aid] = None
        st = self._states[aid]
        st["session_id"] = None
        if self.settings.is_paused(aid):
            st["status"] = "paused"
            st["last_error"] = None
            st["current_activity"] = PAUSED_ACTIVITY
            self.append_log(aid, "system", f"=== {aid.value} kept PAUSED ({self.settings.paused_reason}) ===")
            self._broadcast_panel_update()
            return True

        st["status"] = "idle"
        st["last_error"] = None
        st["current_activity"] = "Restarted — Ready for instructions"

        self.append_log(aid, "system", "=== Agent restarted and ready ===")
        self._broadcast_panel_update()
        return True

    def launch_terminal_window(self, agent_id: AgentId | str) -> dict[str, str]:
        """Opens a visible PowerShell window prepared for the agent (Windows only).

        The window runs scripts/launch-agent-terminal.ps1 from this repository
        with a fixed, validated argument list (no shell string, no user text).
        It only prepares the environment; it never starts the agent CLI, so a
        paused agent's quota is not touched.
        """
        aid = self.resolve_agent_id(agent_id)
        if self.settings.is_paused(aid):
            raise PermissionError(f"agent '{aid.value}' is paused ({self.settings.paused_reason})")
        if sys.platform != "win32":
            raise OSError("dedicated terminal windows are supported on Windows only")
        if not TERMINAL_SCRIPT.is_file():
            raise FileNotFoundError("scripts/launch-agent-terminal.ps1 not found")
        wt = worktree_for(DEFINITIONS_BY_ID[aid], self.settings)
        cmd = ["powershell.exe", "-NoProfile", "-NoExit", "-ExecutionPolicy", "Bypass", "-File", str(TERMINAL_SCRIPT),
               "-AgentId", aid.value, "-Worktree", str(wt)]
        proc = subprocess.Popen(cmd, creationflags=subprocess.CREATE_NEW_CONSOLE)  # type: ignore[attr-defined]
        self.append_log(aid, "system", f"Opened a dedicated terminal window (host PID {proc.pid})")
        return {
            "status": "launched",
            "agent_id": aid.value,
            "detail": f"Terminal window opened for {self._states[aid]['name']} (PID {proc.pid}); the CLI is not started automatically",
        }

    def subscribe(self) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=1000)
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue[dict[str, Any]]) -> None:
        self._subscribers.discard(q)

    def _broadcast(self, frame: dict[str, Any]) -> None:
        dead: list[asyncio.Queue[dict[str, Any]]] = []
        for q in self._subscribers:
            try:
                q.put_nowait(frame)
            except asyncio.QueueFull:
                dead.append(q)
        for q in dead:
            self._subscribers.discard(q)

    def _broadcast_panel_update(self) -> None:
        update = {
            "type": "panels_update",
            "panels": [p.model_dump() for p in self.get_panel_states()],
        }
        self._broadcast(update)
