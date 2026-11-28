"""Agents and probing (API_CONTRACTS.md §2)."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select

from meridian.api.serializers import agent_summary
from meridian.api.state import AppState, get_state
from meridian.db.base import utc_now
from meridian.db.models import AgentModel
from meridian.schemas import AgentId, AgentListResponse, AgentSummary

router = APIRouter(prefix="/api/v1/agents", tags=["agents"])


@router.get("", response_model=AgentListResponse)
async def list_agents(state: AppState = Depends(get_state)) -> AgentListResponse:
    async with state.db.session() as s:
        rows = (await s.scalars(select(AgentModel).order_by(AgentModel.id))).all()
        return AgentListResponse(agents=[agent_summary(r) for r in rows])


@router.post("/{agent_id}/probe", response_model=AgentSummary)
async def probe_agent(
    agent_id: AgentId,
    deep: bool = Query(False, description="Also run the harmless MERIDIAN_ADAPTER_OK prompt (spends tokens)."),
    state: AppState = Depends(get_state),
) -> AgentSummary:
    result = await state.registry.get(agent_id).probe(deep=deep)
    async with state.db.session() as s:
        row = await s.get(AgentModel, agent_id.value)
        if row is None:
            raise HTTPException(404, "agent not registered")
        row.available = result.available
        row.health = result.health.value
        row.cli_version = result.cli_version
        row.provider = result.provider
        row.auth_profile = result.auth_profile
        row.health_detail = result.detail
        if deep:  # a cheap probe says nothing about the model; keep the last deep result
            row.model = result.model
            row.model_verified = result.model_verified
        row.last_probed_at = utc_now()
        await s.commit()
        return agent_summary(row)
