"""Process-wide application state, attached to ``app.state.meridian``."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Request, WebSocket

from meridian.adapters.process_manager import AgentProcessManager
from meridian.adapters.registry import AdapterRegistry
from meridian.api.auth import ApiTokenAuth
from meridian.api.tickets import TicketStore
from meridian.config import MeridianSettings
from meridian.db.session import Database
from meridian.orchestration.approvals import ApprovalManager
from meridian.orchestration.event_bus import EventBus
from meridian.orchestration.scheduler import ExecutionScheduler


@dataclass
class AppState:
    settings: MeridianSettings
    db: Database
    registry: AdapterRegistry
    process_manager: AgentProcessManager
    approval_manager: ApprovalManager
    bus: EventBus
    scheduler: ExecutionScheduler
    auth: ApiTokenAuth
    tickets: TicketStore
    origin_allowlist: frozenset[str]


def get_state(request: Request) -> AppState:
    return request.app.state.meridian


def get_ws_state(websocket: WebSocket) -> AppState:
    return websocket.app.state.meridian
