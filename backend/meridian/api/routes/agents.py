"""Agents and probing (API_CONTRACTS.md §2)."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select

from typing import Any

from meridian.api.serializers import agent_summary
from meridian.api.state import AppState, get_state
from meridian.db.base import utc_now
from meridian.db.models import AgentModel
from meridian.db.models import ExecutionRunModel
from meridian.orchestration.decomposer import PlanError
from meridian.orchestration.scheduler import CapacityError, LifecycleError
from meridian.schemas import (
    AgentId,
    AgentInstructionRequest,
    AgentInstructionResponse,
    ExecutionMode,
    ExecutionStatus,
    TaskCreateRequest,
    AgentListResponse,
    AgentPanelListResponse,
    AgentPanelState,
    AgentSummary,
    TerminalLaunchResponse,
)

router = APIRouter(prefix="/api/v1/agents", tags=["agents"])


@router.post("/ws-ticket")
async def issue_terminal_ws_ticket(state: AppState = Depends(get_state)) -> dict[str, str]:
    """Issues a short-lived single-use ticket for the real-time terminal WebSocket stream."""
    ticket = state.tickets.issue("terminal")
    return {"ticket": ticket}


@router.get("/panels", response_model=AgentPanelListResponse)
async def get_agent_panels(state: AppState = Depends(get_state)) -> AgentPanelListResponse:
    """Returns the real-time live execution state, PID, activity and logs for all 3 CLI agents."""
    panels = state.process_manager.get_panel_states()
    return AgentPanelListResponse(panels=panels)


@router.get("/{agent_id}/panel", response_model=AgentPanelState)
async def get_agent_panel(agent_id: str, state: AppState = Depends(get_state)) -> AgentPanelState:
    """Returns the live panel state for a single agent."""
    return state.process_manager.get_panel_state(_resolve(state, agent_id))


@router.post("/{agent_id}/stop")
async def stop_agent(agent_id: str, state: AppState = Depends(get_state)) -> dict[str, Any]:
    """Terminates the active CLI process tree for this agent."""
    aid = _resolve(state, agent_id)
    stopped = await state.process_manager.stop_agent(aid)
    return {"status": "stopped", "agent_id": aid.value, "was_running": stopped}


@router.post("/{agent_id}/restart")
async def restart_agent(agent_id: str, state: AppState = Depends(get_state)) -> dict[str, Any]:
    """Stops any running process and resets agent state to ready."""
    aid = _resolve(state, agent_id)
    if state.settings.is_paused(aid):
        raise HTTPException(
            status_code=409, detail=f"agent '{aid.value}' is paused ({state.settings.paused_reason})"
        )
    await state.process_manager.restart_agent(aid)
    return {"status": "restarted", "agent_id": aid.value}


@router.post("/{agent_id}/terminal", response_model=TerminalLaunchResponse)
async def launch_agent_terminal(
    agent_id: str, state: AppState = Depends(get_state)
) -> TerminalLaunchResponse:
    """Spawns an independent, visible Windows PowerShell terminal window for the agent."""
    aid = _resolve(state, agent_id)
    if state.settings.is_paused(aid):
        raise HTTPException(
            status_code=409, detail=f"agent '{aid.value}' is paused ({state.settings.paused_reason})"
        )
    try:
        res = state.process_manager.launch_terminal_window(aid)
    except PermissionError as exc:
        raise HTTPException(409, str(exc)) from exc
    except (OSError, FileNotFoundError) as exc:
        raise HTTPException(501, f"cannot open a terminal window here: {exc}") from exc
    return TerminalLaunchResponse(**res)


@router.post("/{agent_id}/instruction", response_model=AgentInstructionResponse, status_code=201)
async def send_agent_instruction(
    agent_id: str, req: AgentInstructionRequest, state: AppState = Depends(get_state)
) -> AgentInstructionResponse:
    """A direct instruction becomes an ordinary single-mode task: scheduled, gated for
    approval when sensitive, recorded in history, streamed to the agent panel."""
    aid = _resolve(state, agent_id)
    if state.settings.is_paused(aid):
        raise HTTPException(status_code=422, detail=f"agent '{aid.value}' is paused ({state.settings.paused_reason})")
    resume = await state.scheduler.last_session(aid) if req.resume_session and not req.reset_session else None
    task_req = TaskCreateRequest(
        title=(req.title or req.instruction.splitlines()[0])[:200] or "Direct instruction",
        prompt=req.instruction, mode=ExecutionMode.SINGLE, primary_agent=aid,
        permission_profile=req.permission_profile, require_approval=req.require_approval,
        metadata={"source": "agent_panel"},
    )
    try:
        task_id, execution_id = await state.scheduler.create(
            task_req, internal_meta={"resume_session_id": resume} if resume else None)
    except PlanError as exc:
        raise HTTPException(422, str(exc)) from exc
    async with state.db.session() as s:
        status = (await s.get(ExecutionRunModel, execution_id)).status
    if status == ExecutionStatus.PENDING.value:
        try:
            await state.scheduler.start(execution_id)
        except CapacityError as exc:
            raise HTTPException(429, str(exc)) from exc
        except LifecycleError as exc:
            raise HTTPException(409, str(exc)) from exc
        async with state.db.session() as s:
            status = (await s.get(ExecutionRunModel, execution_id)).status
    return AgentInstructionResponse(agent_id=aid.value, task_id=task_id, execution_id=execution_id,
                                    status=status, resumed_session=bool(resume))


def _resolve(state: AppState, agent_id: str) -> AgentId:
    try:
        return state.process_manager.resolve_agent_id(agent_id)
    except ValueError as exc:
        raise HTTPException(404, f"unknown agent '{agent_id}'") from exc


@router.get("", response_model=AgentListResponse)
async def list_agents(state: AppState = Depends(get_state)) -> AgentListResponse:
    async with state.db.session() as s:
        rows = (await s.scalars(select(AgentModel).order_by(AgentModel.id))).all()
        return AgentListResponse(agents=[agent_summary(r, settings=state.settings) for r in rows])


@router.post("/{agent_id}/probe", response_model=AgentSummary)
async def probe_agent(
    agent_id: str,
    deep: bool = Query(False, description="Also run the harmless MERIDIAN_ADAPTER_OK prompt (spends tokens)."),
    state: AppState = Depends(get_state),
) -> AgentSummary:
    aid = _resolve(state, agent_id)
    if deep and state.settings.is_paused(aid):
        raise HTTPException(
            status_code=409, detail=f"agent '{aid.value}' is paused ({state.settings.paused_reason})"
        )
    result = await state.registry.get(aid).probe(deep=deep)
    is_paused = state.settings.is_paused(aid)
    async with state.db.session() as s:
        row = await s.get(AgentModel, aid.value)
        if row is None:
            raise HTTPException(404, "agent not registered")
        row.available = False if is_paused else result.available
        row.health = "paused" if is_paused else result.health.value
        row.cli_version = result.cli_version
        row.provider = result.provider
        row.auth_profile = result.auth_profile
        row.health_detail = result.detail
        if deep:  # a cheap probe says nothing about the model; keep the last deep result
            row.model = result.model
            row.model_verified = result.model_verified
        row.last_probed_at = utc_now()
        await s.commit()
        return agent_summary(row, settings=state.settings)
