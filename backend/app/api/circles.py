"""Circle management routes — create, signal, status.

M2: routes are declared with their full request/response schemas so the
OpenAPI contract is complete for Dev B, but return 501 until the real
logic lands in M4. Mock data is served separately at /mocks/{name} in M3.
"""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, status
from fastapi.responses import JSONResponse

from app.models.schemas import (
    Circle,
    CircleCreate,
    CircleStatus,
    ErrorBody,
    SignalAck,
    SignalIn,
)

router = APIRouter()


def _not_implemented(endpoint: str) -> JSONResponse:
    """Uniform 501 for stub routes. Replaced by real logic in M4+."""
    return JSONResponse(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        content=ErrorBody(
            error={
                "code": "not_implemented",
                "message": f"{endpoint} is declared in the contract but not yet "
                f"implemented. Use GET /mocks/{endpoint} for mock data.",
            }
        ).model_dump(),
    )


@router.post("/circles", response_model=Circle, status_code=status.HTTP_201_CREATED)
def create_circle(body: CircleCreate) -> JSONResponse:
    """Create a circle (hostel, floor, group)."""
    return _not_implemented("circles_create")


@router.post("/circles/{circle_id}/signal", response_model=SignalAck)
def signal(circle_id: str, body: SignalIn) -> JSONResponse:
    """Member taps 'I'm in' with preferences."""
    return _not_implemented("circles_signal")


@router.get("/circles/{circle_id}/status", response_model=CircleStatus)
def circle_status(circle_id: str) -> JSONResponse:
    """Who is in tonight, window open or closed."""
    return _not_implemented("circles_status")
