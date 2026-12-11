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

from pydantic import BaseModel, ConfigDict, Field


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
# Shared base
# --------------------------------------------------------------------------


class ContractBase(BaseModel):
    """Base for every contract model.

    ``extra="forbid"`` is the whole point: if Dev A adds a field and forgets
    to tell Dev B (or vice versa), the API rejects the request loudly with a
    422 instead of silently dropping the field. This catches contract drift
    at request time, not at demo time.
    """

    model_config = ConfigDict(populate_by_name=True, extra="forbid")


# --------------------------------------------------------------------------
# Circle + signal
# --------------------------------------------------------------------------


class MemberRef(ContractBase):
    """A lightweight reference to a circle member."""

    member_id: str = Field(..., description="Stable member identifier")
    name: str = Field(..., description="Display name")
    room: Optional[str] = Field(None, description="Hostel room, e.g. '214'")


class CircleCreate(ContractBase):
    """Body for POST /circles."""

    name: str = Field(..., description="Circle name, e.g. 'Hostel H1 · Late Night'")
    hostel: str = Field(..., description="Hostel identifier, e.g. 'H1'")
    floor: Optional[str] = Field(None, description="Floor, if the circle is floor-scoped")
    window_minutes: int = Field(
        15, ge=1, le=60, description="Pooling window in minutes (10–15 typical)"
    )


class Circle(ContractBase):
    """A standing circle. Returned by POST /circles and GET /circles/{id}/status."""

    circle_id: str
    name: str
    hostel: str
    floor: Optional[str] = None
    members: List[MemberRef] = Field(default_factory=list)
    window_minutes: int = 15
    created_at: datetime


class SignalIn(ContractBase):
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


class SignalAck(ContractBase):
    """Acknowledgement that a signal was recorded."""

    circle_id: str
    member_id: str
    budget: int
    diet: Diet
    time_limit_min: int
    craving: Optional[str] = None
    signal_at: datetime


class CircleStatus(ContractBase):
    """Response for GET /circles/{id}/status — who is in, is the window open."""

    circle_id: str
    name: str
    members: List[MemberRef] = Field(default_factory=list)
    signals: List[SignalAck] = Field(default_factory=list)
    is_open: bool = Field(..., description="True if the pooling window is still open")
    window_closes_at: Optional[datetime] = None
    server_time: Optional[datetime] = Field(
        None, description="Server clock at response time, so clients can show a countdown without trusting their own clock"
    )


# --------------------------------------------------------------------------
# Restaurant menu (for the 'View menu' screen)
# --------------------------------------------------------------------------

class MenuItemOut(ContractBase):
    item_id: str
    name: str
    price: int
    diet: Diet


class RestaurantMenuOut(ContractBase):
    restaurant_id: str
    name: str
    cuisine: str = ""
    is_veg: bool = False
    price_for_two: int = 0
    prep_time_min: int = 0
    eta_min: int = Field(0, description="prep time + ride, as used by the proposal solver")
    tags: List[str] = Field(default_factory=list)
    items: List[MenuItemOut] = Field(default_factory=list)


# --------------------------------------------------------------------------
# Proposal (agent output)
# --------------------------------------------------------------------------


class ProposalItem(ContractBase):
    """One line in the combined cart."""

    name: str
    quantity: int = Field(..., ge=1)
    price: int = Field(..., ge=0, description="Per-unit price in rupees")
    diet: Diet
    assigned_to: List[str] = Field(
        default_factory=list,
        description="member_ids this item is intended for (may be empty = shared)",
    )


class SharePerMember(ContractBase):
    """How the combined cart cost is split across members."""

    member_id: str
    share: int = Field(..., ge=0, description="This member's share in rupees")
    items: List[str] = Field(default_factory=list, description="Item names in their share")


class WhyFits(ContractBase):
    """One human-readable reason the proposal fits the group."""

    reason: str = Field(
        ..., description="e.g. '6/6 members within budget', 'avg ₹148/head'"
    )
    kind: str = Field(
        ..., description="budget | diet | time | price | other (for UI styling)"
    )


class Alternative(ContractBase):
    """A fallback restaurant/option shown alongside the top proposal."""

    restaurant: str
    reason: str = Field(..., description="Why this is a good fallback")
    restaurant_id: Optional[str] = Field(
        None, description="Pass to POST /circles/{id}/propose to switch to this restaurant"
    )


class ProposeIn(ContractBase):
    """Optional body for POST /circles/{circle_id}/propose."""

    restaurant_id: Optional[str] = Field(
        None, description="Build the proposal around this restaurant (e.g. the alternative)"
    )
    exclude: List[str] = Field(
        default_factory=list, description="Restaurant ids to skip ('give me another option')"
    )


class Proposal(ContractBase):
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


class ApproveIn(ContractBase):
    """Body for POST /proposals/{id}/approve — a member approves their share."""

    member_id: str
    approved: bool = Field(True, description="False = this member rejects")


class ApproveAck(ContractBase):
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


class PoolMatchIn(ContractBase):
    """Body for POST /pools/match."""

    circle_id: str
    proposal_id: str
    window_minutes: int = Field(15, ge=1, le=60)


class Pool(ContractBase):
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


class PlaceAck(ContractBase):
    """Response for POST /orders/{pool_id}/place."""

    order_id: str
    pool_id: str
    status: str = Field("placed", description="Initial order status")
    mode: OrderMode = Field(
        ..., description="live = real MCP, simulated = our backend"
    )


class TrackEvent(ContractBase):
    """One stage in the delivery timeline."""

    stage: TripStage
    label: str = Field(..., description="Human-readable stage label")
    eta_min: Optional[int] = Field(None, description="ETA from this stage, in minutes")
    occurred_at: Optional[datetime] = None


class TrackTimeline(ContractBase):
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


class CrossSellCard(ContractBase):
    """One cross-sell suggestion (Instamart snack or Dineout outing)."""

    kind: str = Field(..., description="instamart | dineout")
    title: str
    subtitle: str = Field(..., description="One-line pitch")
    price: Optional[int] = Field(None, ge=0, description="Indicative price in rupees")
    cta: str = Field(..., description="Button label, e.g. 'Add snacks', 'Reserve'")


class Suggestions(ContractBase):
    """Response for GET /suggestions/{circle_id}."""

    circle_id: str
    cards: List[CrossSellCard] = Field(default_factory=list)


# --------------------------------------------------------------------------
# Pool economics (M12) — the slide-4 numbers: solo vs pooled cost/head
# --------------------------------------------------------------------------


class EconomicsLine(ContractBase):
    """One bar of the slide-4 waterfall (who gains or loses, and how much)."""

    party: str = Field(..., description="student | rider | swiggy | planet")
    label: str = Field(..., description="Short label, e.g. 'Delivery fees saved'")
    amount: float = Field(..., description="Rupees (or kg CO2 for party=planet); negative = cost")


class PoolEconomics(ContractBase):
    """Response for GET /circles/{circle_id}/economics.

    The numbers behind the pooling pitch (slide 4 of the deck): what the
    group would pay ordering solo vs pooled, the per-head saving, delivery
    fees avoided, and the CO₂ the saved trips represent.
    """

    circle_id: str
    pool_id: Optional[str] = Field(None, description="Pool id if matched, else None")
    member_count: int = Field(..., ge=1, description="Members in the pool")
    trips_saved: int = Field(..., ge=0, description="Solo trips avoided = member_count − 1")

    # Cost model — all in rupees.
    food_total: int = Field(..., ge=0, description="Combined cart total")
    delivery_fee: int = Field(..., ge=0, description="Per-trip Swiggy delivery fee")
    solo_cost_per_head: int = Field(
        ..., ge=0,
        description="Cost/head if every member ordered alone (food + own delivery fee)",
    )
    pooled_cost_per_head: int = Field(
        ..., ge=0,
        description="Cost/head pooled (food + one shared delivery fee)",
    )
    saving_per_head: int = Field(..., ge=0, description="solo − pooled, per head")
    saving_pct: float = Field(
        ..., ge=0.0, description="saving_per_head / solo_cost_per_head, as a fraction (0.0–1.0)"
    )
    delivery_fees_saved: int = Field(
        ..., ge=0, description="trips_saved × delivery_fee, in rupees"
    )

    # Environmental — the carbon the saved delivery trips represent.
    co2_kg_saved: float = Field(
        ..., ge=0.0, description="Estimated kg CO₂ avoided (trips_saved × 0.5 kg/trip)"
    )

    # Human-readable headline for the slide.
    headline: str = Field(
        ..., description="e.g. 'Pool 9 students → save ₹120/head, 8 trips, 4 kg CO₂'"
    )

    # --- Three-sided economics (rider + Swiggy + student discount) --------
    # Every figure below is derived from the labelled assumptions in
    # ``assumptions`` — replace them with measured numbers from the
    # one-floor pooling experiment before the final pitch.
    student_discount_total: int = Field(
        0, ge=0, description="Pool promo given to the group (₹), % of food total"
    )
    student_discount_per_head: int = Field(0, ge=0)
    total_saving_per_head: int = Field(
        0, ge=0, description="saving_per_head + student_discount_per_head"
    )
    rider_solo_earnings: int = Field(0, ge=0, description="Rider pay if every order were a separate trip")
    rider_pooled_earnings: int = Field(0, ge=0, description="Rider pay for the one pooled trip incl. batch bonus")
    rider_batch_bonus: int = Field(0, ge=0, description="Extra pay for batching extra orders into one trip")
    rider_solo_hourly: int = Field(0, ge=0, description="Rider ₹/hour doing separate single-order trips")
    rider_pooled_hourly: int = Field(0, ge=0, description="Rider ₹/hour on the one pooled trip (frees time for more orders)")
    swiggy_solo_net_margin: int = Field(0, description="Swiggy net margin if every member ordered alone (₹)")
    swiggy_pooled_net_margin: int = Field(0, description="Swiggy net margin for the pooled order (₹)")
    swiggy_margin_delta: int = Field(0, description="pooled − solo; positive = Swiggy earns more by pooling")
    waterfall: List[EconomicsLine] = Field(
        default_factory=list, description="Ordered bars for the slide-4 waterfall"
    )
    assumptions: Dict[str, float] = Field(
        default_factory=dict, description="Constants used (assumed until measured)"
    )
    inputs_are_assumed: bool = Field(
        True, description="True until the constants are replaced with measured values"
    )


# --------------------------------------------------------------------------
# Errors
# --------------------------------------------------------------------------


class ErrorBody(ContractBase):
    """Uniform error envelope. Every 4xx/5xx returns this shape."""

    error: Dict[str, str] = Field(
        ..., description="{code, message} — code is machine-readable"
    )


# --------------------------------------------------------------------------
# Agent (M7) — conversational layer over the deterministic core
# --------------------------------------------------------------------------


class AgentMessage(ContractBase):
    """One turn in the agent conversation. role ∈ {user, assistant}."""

    role: str = Field(..., description="user | assistant")
    content: str


class AgentTurnIn(ContractBase):
    """Request body for POST /circles/{circle_id}/agent."""

    member_id: str = Field(..., description="The member driving this conversation")
    message: str = Field(..., description="The member's latest message")
    history: List[AgentMessage] = Field(
        default_factory=list,
        description="Prior conversation turns (so the LLM has context)",
    )
    resume_step: Optional[str] = Field(
        None,
        description=(
            "Resume the journey at this step instead of restarting at intake. "
            "One of: intake, cart, place. Use 'cart' when the user is replying "
            "to a presented proposal (approve/edit)."
        ),
    )


class AgentTurnOut(ContractBase):
    """Response for POST /circles/{circle_id}/agent.

    Carries the assistant's reply, the current journey step, and — when the
    agent produced a proposal or placed an order — those objects too, so the
    client can render them inline rather than re-fetching.
    """

    circle_id: str
    member_id: str
    reply: str = Field(..., description="The assistant's message for this turn")
    step: str = Field(
        ...,
        description="intake|retrieve|optimise|cart|pool|place|cross_sell|done",
    )
    pending_question: Optional[str] = Field(
        None, description="Set when the agent needs more info before proceeding"
    )
    proposal: Optional[Proposal] = Field(
        None, description="Set after the optimise step produces a fit"
    )
    order_id: Optional[str] = Field(None, description="Set after the place step")
    error: Optional[str] = Field(None, description="Non-fatal error, if any")
    history: List[AgentMessage] = Field(
        default_factory=list, description="Full conversation history including this turn"
    )
