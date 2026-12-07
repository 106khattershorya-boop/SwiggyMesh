"""Health check router."""
from __future__ import annotations

from fastapi import APIRouter

from app.config import get_settings

router = APIRouter()


@router.get("/health")
def health() -> dict:
    """Liveness probe. Returns the running mode so the frontend can show it."""
    settings = get_settings()
    return {
        "status": "ok",
        "mcp_mode": settings.mcp_mode,
        "demo_mode": settings.demo_mode,
    }
