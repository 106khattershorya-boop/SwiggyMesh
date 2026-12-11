"""Developer routes — reset the in-memory state between demo takes.

``POST /dev/reset`` clears circles, proposals, pools, carts and orders, then
reseeds the hero circle (and its pool partner) so a recording can be repeated
from a clean start without restarting uvicorn.

Enabled when ``DEMO_MODE=true`` or ``ENABLE_DEV_ROUTES=true``; otherwise the
route returns 404 so it can never wipe state in a real deployment.
"""
from __future__ import annotations

from fastapi import APIRouter

from app.api.errors import ContractError
from app.config import get_settings
from app.services.demo_seed import DEMO_CIRCLE_ID, DEMO_POOL_CIRCLE_ID, seed_demo_state
from app.store.memory import get_store
from app.tools.llm_client import reset_llm_client
from app.tools.mcp_client import reset_seed_state

router = APIRouter()


@router.post("/dev/reset", tags=["dev"])
def dev_reset(reseed: bool = True) -> dict:
    """Wipe all state; reseed the demo circles unless ``?reseed=false``."""
    settings = get_settings()
    if not (settings.demo_mode or settings.enable_dev_routes):
        raise ContractError(
            status_code=404,
            code="not_found",
            message="Dev routes are disabled. Set DEMO_MODE=true or ENABLE_DEV_ROUTES=true.",
        )
    get_store().reset()
    reset_seed_state()
    reset_llm_client()
    seeded = []
    if reseed:
        seed_demo_state()
        seeded = [DEMO_CIRCLE_ID, DEMO_POOL_CIRCLE_ID]
    return {"reset": True, "seeded_circles": seeded}
