"""GET /health (API_CONTRACTS.md §1)."""

from fastapi import APIRouter, Depends

from meridian.api.state import AppState, get_state
from meridian.config import display_path
from meridian.schemas import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def health(state: AppState = Depends(get_state)) -> HealthResponse:
    db_ok = await state.db.ping()
    return HealthResponse(
        status="ok" if db_ok else "degraded",
        service=state.settings.service_name,
        version=state.settings.version,
        meridian_home=display_path(state.settings.home),
        database="connected" if db_ok else "unavailable",
    )
