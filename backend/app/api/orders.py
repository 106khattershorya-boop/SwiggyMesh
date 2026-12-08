"""Order placement and tracking routes."""
from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.models.schemas import PlaceAck, TrackTimeline

from app.api.circles import _not_implemented

router = APIRouter()


@router.post("/orders/{pool_id}/place", response_model=PlaceAck)
def place_order(pool_id: str) -> JSONResponse:
    """Place the pooled order (MCP or simulated)."""
    return _not_implemented("orders_place")


@router.get("/orders/{order_id}/track", response_model=TrackTimeline)
def track_order(order_id: str) -> JSONResponse:
    """Status timeline for the tracking screen."""
    return _not_implemented("orders_track")
