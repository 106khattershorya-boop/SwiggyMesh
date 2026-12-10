"""Circle management routes — create, signal, status.

M4: real in-memory implementation. The store is process-local (see
``app.store.memory``); DEMO_MODE reseeds a hero circle on boot so the demo
video runs deterministically.
"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, status

from app.api.errors import bad_request, not_found
from app.logging_config import get_logger, metrics
from app.models.schemas import (
    Circle,
    CircleCreate,
    CircleStatus,
    MemberRef,
    PoolEconomics,
    SignalAck,
    SignalIn,
)
from app.services.economics import EconomicsCalculator
from app.store.memory import MemoryStore, get_store

router = APIRouter()
log = get_logger("app.api.circles")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# --------------------------------------------------------------------------
# POST /circles
# --------------------------------------------------------------------------

@router.post("/circles", response_model=Circle, status_code=status.HTTP_201_CREATED)
def create_circle(body: CircleCreate, store: MemoryStore = Depends(get_store)) -> Circle:
    """Create a circle (hostel, floor, group)."""
    rec = store.create_circle(body)
    metrics().inc("circles_created")
    log.info("circle created", extra={"circle_id": rec.circle_id, "hostel": rec.hostel})
    return Circle(
        circle_id=rec.circle_id,
        name=rec.name,
        hostel=rec.hostel,
        floor=rec.floor,
        members=rec.members,
        window_minutes=rec.window_minutes,
        created_at=rec.created_at,
    )


# --------------------------------------------------------------------------
# POST /circles/{circle_id}/signal
# --------------------------------------------------------------------------

@router.post("/circles/{circle_id}/signal", response_model=SignalAck)
def signal(
    circle_id: str,
    body: SignalIn,
    store: MemoryStore = Depends(get_store),
) -> SignalAck:
    """Member taps 'I'm in' with preferences.

    Idempotent per member — signaling again updates the prior signal.
    Rejected (400 window_closed) if the pooling window has already closed.
    """
    rec = store.get_circle(circle_id)
    if rec is None:
        raise not_found("circle", circle_id)

    now = _utcnow()
    if not rec.is_open(now):
        raise bad_request(
            "window_closed",
            f"The pooling window for circle '{circle_id}' closed at "
            f"{rec.window_closes_at.isoformat()}.",
        )

    ack = SignalAck(
        circle_id=circle_id,
        member_id=body.member_id,
        budget=body.budget,
        diet=body.diet,
        time_limit_min=body.time_limit_min,
        craving=body.craving,
        signal_at=now,
    )
    store.add_signal(circle_id, ack)
    metrics().inc("signals_received")
    log.info(
        "signal received",
        extra={"circle_id": circle_id, "member_id": body.member_id, "diet": body.diet},
    )

    # Auto-register the member on the circle if not already present, so the
    # status endpoint can list who's in. A real product would have an explicit
    # join step; for the prototype, signaling IS joining.
    if not any(m.member_id == body.member_id for m in rec.members):
        store.add_member(
            circle_id,
            MemberRef(member_id=body.member_id, name=body.member_id, room=None),
        )

    return ack


# --------------------------------------------------------------------------
# GET /circles/{circle_id}/status
# --------------------------------------------------------------------------

@router.get("/circles/{circle_id}/status", response_model=CircleStatus)
def circle_status(circle_id: str, store: MemoryStore = Depends(get_store)) -> CircleStatus:
    """Who is in tonight, window open or closed."""
    rec = store.get_circle(circle_id)
    if rec is None:
        raise not_found("circle", circle_id)
    return CircleStatus(
        circle_id=rec.circle_id,
        name=rec.name,
        members=rec.members,
        signals=rec.signals,
        is_open=rec.is_open(),
        window_closes_at=rec.window_closes_at,
    )


# --------------------------------------------------------------------------
# GET /circles/{circle_id}/economics  (M12 — slide-4 numbers)
# --------------------------------------------------------------------------

@router.get("/circles/{circle_id}/economics", response_model=PoolEconomics)
def circle_economics(
    circle_id: str,
    delivery_fee: int | None = None,
    co2_per_trip: float | None = None,
    store: MemoryStore = Depends(get_store),
) -> PoolEconomics:
    """Solo vs pooled cost model for this circle (and its pool, if matched).

    Returns the slide-4 numbers: cost/head solo vs pooled, saving/head and
    %, delivery fees avoided, and the CO₂ the saved trips represent.

    Optional query params (Sun 13 — "economics model from real survey and
    experiment numbers") let the caller re-run the model against measured
    inputs instead of the default ₹45/0.5 kg assumptions::

        GET /circles/{id}/economics?delivery_fee=38&co2_per_trip=0.42

    Omitting both uses the documented defaults (see app.services.economics).
    """
    if store.get_circle(circle_id) is None:
        raise not_found("circle", circle_id)
    return EconomicsCalculator(
        store,
        delivery_fee=delivery_fee,
        co2_per_trip=co2_per_trip,
    ).calculate(circle_id)
