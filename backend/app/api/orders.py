"""Order placement and tracking routes.

M4: still stubs. Real place/track land in M9 (orders + tracking).
"""
from __future__ import annotations

from fastapi import APIRouter

from app.api.errors import raise_not_implemented
from app.models.schemas import PlaceAck, TrackTimeline

router = APIRouter()


@router.post("/orders/{pool_id}/place", response_model=PlaceAck)
def place_order(pool_id: str) -> PlaceAck:
    """Place the pooled order (MCP or simulated)."""
    raise raise_not_implemented("orders_place")


@router.get("/orders/{order_id}/track", response_model=TrackTimeline)
def track_order(order_id: str) -> TrackTimeline:
    """Status timeline for the tracking screen."""
    raise raise_not_implemented("orders_track")
