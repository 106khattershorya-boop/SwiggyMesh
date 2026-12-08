"""Pydantic models — the single source of truth for the API contract.

These models ARE the contract. ``app.main:app`` exposes them at
``/openapi.json`` and ``contract/openapi.yaml`` is exported from them by
``app.tools.dump_openapi``. Dev B reads either form; both are kept in sync
because they come from the same FastAPI app.

Field names are snake_case in the API. The frontend maps to camelCase on its
side — that mapping is Dev B's concern, not the contract's.

Naming follows the build plan endpoint table (section 4):
    POST /circles
    POST /circles/{id}/signal
    GET  /circles/{id}/status
    POST /circles/{id}/propose
    POST /proposals/{id}/approve
    POST /pools/match
    POST /orders/{pool_id}/place
    GET  /orders/{id}/track
    GET  /suggestions/{circle_id}
"""
from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional

from pydantic import BaseModel, Field


# --------------------------------------------------------------------------
# Enums
# --------------------------------------------------------------------------


class Diet(str, Enum):
    """Dietary constraint. Hard filter in scoring — never overridden."""

    VEG = "veg"
    NON_VEG = "non_veg"
    EGGETARIAN = "eggetarian"
    JAIN = "jain"


class OrderMode(str, Enum):
    """How an order was placed. Surfaced to the UI so the video is honest."""

    LIVE = "live"          # real Swiggy MCP call
    SIMULATED = "simulated"  # our own backend, no MCP order placement


class TripStage(str, Enum):
    """Stages of a pooled delivery, in order."""

    PLACED = "placed"
    ACCEPTED = "accepted"
    PREPARING = "preparing"
    PICKED_UP = "picked_up"
    DELIVERED_AT_GATE = "delivered_at_gate"


class ProposalStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    NO_FIT = "no_fit"


# --------------------------------------------------------------------------
# Shared primitives
# --------------------------------------------------------------------------


class ORMBase(BaseModel):
    """Models here are transport-only — no ORM, so no from_orm config."""

    model_config = {"populate_by_name": True, "extra": "forbid"}


class Money(BaseModel):
    """Monetary amount in INR. Whole-rupee precision for student use."""

    amount: int = Field(..., ge=0, description="Amount in whole rupees (INR)")
    currency: str = Field("INR", description="ISO 4217 currency code")


# --------------------------------------------------------------------------
# Circle + signal
# --------------------------------------------------------------------------


class MemberRef(BaseModel):
    """A lightweight reference to a circle member."""

    member_id: str = Field(..., description="Stable member identifier")
    name: str = Field(..., description="Display name")
    room: Optional[str] = Field(None, description="Hostel room, e.g. '214'")


class CircleCreate(BaseModel):
    """Body for POST /circles."""

    name: str = Field(..., description="Circle name, e.g. 'Hostel H1 · Late Night'")
    hostel: str = Field(..., description="Hostel identifier, e.g. 'H1'")
    floor: Optional[str] = Field(None, description="Floor, if the circle is floor-scoped")
    window_minutes: int = Field(
        15, ge=1, le=60, description="Pooling window in minutes (10–15 typical)"
    )


class Circle(BaseModel):
    """A standing circle. Returned by POST /circles and GET /circles/{id}/status."""

    circle_id: str
    name: str
    hostel: str
    floor: Optional[str] = None
    members: List[MemberRef] = Field(default_factory=list)
    window_minutes: int = 15
    created_at: datetime


class SignalIn(BaseModel):
    """Body for POST /circles/{id}/signal — a member taps 'I'm in' with prefs."""

    member_id: str
    budget: int = Field(..., ge=0, description="Max the member will pay, in rupees")
    diet: Diet
    time_limit_min: int = Field(
        ..., ge=5, le=120, description="Minutes within which food must arrive"
    )
    craving: Optional[str] = Field(
        None, description="Free-text craving, e.g. 'something cheesy'"
    )


class SignalAck(BaseModel):
    """Acknowledgement that a signal was recorded."""

    circle_id: str
    member_id: str
    budget: int
    diet: Diet
    time_limit_min: int
    craving: Optional[str] = None
    signal_at: datetime


class CircleStatus(BaseModel):
    """Response for GET /circles/{id}/status — who is in, is the window open."""

    circle_id: str
    name: str
    members: List[MemberRef] = Field(default_factory=list)
    signals: List[SignalAck] = Field(default_factory=list)
    is_open: bool = Field(..., description="True if the pooling window is still open")
    window_closes_at: Optional[datetime] = None


# --------------------------------------------------------------------------
# Proposal (agent output)
# --------------------------------------------------------------------------


class ProposalItem(BaseModel):
    """One line in the combined cart."""

    name: str
    quantity: int = Field(..., ge=1)
    price: int = Field(..., ge=0, description="Per-unit price in rupees")
    diet: Diet
    assigned_to: List[str] = Field(
        default_factory=list,
        description="member_ids this item is intended for (may be empty = shared)",
    )


class SharePerMember(BaseModel):
    """How the combined cart cost is split across members."""

    member_id: str
    share: int = Field(..., ge=0, description="This member's share in rupees")
    items: List[str] = Field(default_factory=list, description="Item names in their share")


class WhyFits(BaseModel):
    """One human-readable reason the proposal fits the group."""

    reason: str = Field(
        ..., description="e.g. '6/6 members within budget', 'avg ₹148/head'"
    )
    kind: str = Field(
        ..., description="budget | diet | time | price | other (for UI styling)"
    )


class Alternative(BaseModel):
    """A fallback restaurant/option shown alongside the top proposal."""

    restaurant: str
    reason: str = Field(..., description="Why this is a good fallback")


class Proposal(BaseModel):
    """Response for POST /circles/{id}/propose."""

    proposal_id: str
    circle_id: str
    status: ProposalStatus
    restaurant: Optional[str] = Field(None, description="Chosen restaurant name")
    restaurant_id: Optional[str] = None
    items: List[ProposalItem] = Field(default_factory=list)
    total: int = Field(0, ge=0, description="Combined cart total in rupees")
    share_per_member: List[SharePerMember] = Field(default_factory=list)
    eta_min: Optional[int] = Field(None, description="Estimated minutes to gate delivery")
    why_fits: List[WhyFits] = Field(default_factory=list)
    alternative: Optional[Alternative] = None
    created_at: datetime


# --------------------------------------------------------------------------
# Approve
# --------------------------------------------------------------------------


class ApproveIn(BaseModel):
    """Body for POST /proposals/{id}/approve — a member approves their share."""

    member_id: str
    approved: bool = Field(True, description="False = this member rejects")


class ApproveAck(BaseModel):
    """Response for POST /proposals/{id}/approve."""

    proposal_id: str
    approvals: Dict[str, bool] = Field(
        default_factory=dict,
        description="member_id → approved? (only members who have responded)",
    )
    ready_to_place: bool = Field(
        ..., description="True once every member has approved"
    )


# --------------------------------------------------------------------------
# Pool
# --------------------------------------------------------------------------


class PoolMatchIn(BaseModel):
    """Body for POST /pools/match."""

    circle_id: str
    proposal_id: str
    window_minutes: int = Field(15, ge=1, le=60)


class Pool(BaseModel):
    """A pooled multi-drop trip. Response for POST /pools/match."""

    pool_id: str
    rooms: List[str] = Field(
        ..., description="Rooms included, e.g. ['214', '108']"
    )
    gate_point: str = Field(..., description="Single hand-off point, e.g. 'H1 Gate A'")
    trips_saved: int = Field(
        ..., ge=0, description="Delivery trips avoided by pooling (N orders → 1 trip)"
    )
    member_count: int = Field(..., ge=1)
    total: int = Field(..., ge=0, description="Combined order total in rupees")
    matched_at: datetime


# --------------------------------------------------------------------------
# Order + tracking
# --------------------------------------------------------------------------


class PlaceAck(BaseModel):
    """Response for POST /orders/{pool_id}/place."""

    order_id: str
    pool_id: str
    status: str = Field("placed", description="Initial order status")
    mode: OrderMode = Field(
        ..., description="live = real MCP, simulated = our backend"
    )


class TrackEvent(BaseModel):
    """One stage in the delivery timeline."""

    stage: TripStage
    label: str = Field(..., description="Human-readable stage label")
    eta_min: Optional[int] = Field(None, description="ETA from this stage, in minutes")
    occurred_at: Optional[datetime] = None


class TrackTimeline(BaseModel):
    """Response for GET /orders/{id}/track."""

    order_id: str
    current_stage: TripStage
    eta_min: int = Field(..., ge=0, description="ETA to gate delivery from now")
    rider_label: Optional[str] = Field(None, description="e.g. 'Rider RA-214'")
    gate_point: str
    events: List[TrackEvent] = Field(default_factory=list)
    mode: OrderMode


# --------------------------------------------------------------------------
# Cross-sell
# --------------------------------------------------------------------------


class CrossSellCard(BaseModel):
    """One cross-sell suggestion (Instamart snack or Dineout outing)."""

    kind: str = Field(..., description="instamart | dineout")
    title: str
    subtitle: str = Field(..., description="One-line pitch")
    price: Optional[int] = Field(None, ge=0, description="Indicative price in rupees")
    cta: str = Field(..., description="Button label, e.g. 'Add snacks', 'Reserve'")


class Suggestions(BaseModel):
    """Response for GET /suggestions/{circle_id}."""

    circle_id: str
    cards: List[CrossSellCard] = Field(default_factory=list)


# --------------------------------------------------------------------------
# Errors
# --------------------------------------------------------------------------


class ErrorBody(BaseModel):
    """Uniform error envelope. Every 4xx/5xx returns this shape."""

    error: Dict[str, str] = Field(
        ..., description="{code, message} — code is machine-readable"
    )
