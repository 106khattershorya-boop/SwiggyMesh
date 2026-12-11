"""Order placement and tracking routes.

M5: real implementation via the unified Swiggy MCP client
(``app.tools.mcp_client``). Works in all three modes:

    seed  → builds a local cart from menu data, generates a fake orderId,
            returns a 5-stage timeline. Default for the prototype.
    mock  → returns the canned contract/mocks/orders_track.json
    live  → calls the real Swiggy MCP Food server (place_food_order,
            track_food_order). Requires ``MCP_MODE=live`` + a logged-in token.

M9: ``place`` is now pool-aware. The ``pool_id`` path param is resolved to
the pool's anchor circle (the member whose proposal drives the pooled
cart) via :meth:`MemoryStore.find_anchor_for_pool`. For backward
compatibility a raw ``circle_id`` is still accepted — the agent and the
pre-pooling tests pass circle ids directly. The gate point comes from the
anchor circle's hostel.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, status

from app.config import get_settings
from app.api.errors import bad_request, not_found
from app.models.schemas import (
    OrderMode, PlaceAck, ProposalStatus, TrackEvent, TrackTimeline, TripStage,
)
from app.store.memory import CircleRecord, MemoryStore, get_store
from app.tools.mcp_client import SwiggyMCPClient, SwiggyMCPError, get_mcp_client

router = APIRouter()


# --------------------------------------------------------------------------
# Resolve a pool_id / circle_id → the anchor CircleRecord
# --------------------------------------------------------------------------

def _resolve_anchor(pool_or_circle_id: str, store: MemoryStore) -> CircleRecord:
    """Resolve a path param to the circle whose proposal drives the order.

    Order of resolution:
      1. If ``pool_or_circle_id`` matches a known pool, return that pool's
         anchor (the member with a proposal).
      2. Else if it matches a circle id directly, return that circle.
      3. Else 404.

    Pool takes precedence so a real ``pool_id`` from /pools/match is
    honoured even if a circle happens to share its id namespace.
    """
    anchor = store.find_anchor_for_pool(pool_or_circle_id)
    if anchor is not None:
        return anchor
    circle = store.get_circle(pool_or_circle_id)
    if circle is not None:
        return circle
    raise not_found("pool_or_circle", pool_or_circle_id)


# --------------------------------------------------------------------------
# Hostel gate point lookup (used by both place and track)
# --------------------------------------------------------------------------

def _gate_point_for_circle(circle_id: str, store: MemoryStore) -> str:
    """Return the canonical gate hand-off point for a circle's hostel.

    Reads data/seed/hostels.json. In live mode the addressId returned by
    Swiggy's get_addresses IS the gate point, so this is only used to label
    the tracking screen.
    """
    import json
    from pathlib import Path

    rec = store.get_circle(circle_id)
    if rec is None:
        raise not_found("circle", circle_id)
    hostels_path = Path(__file__).resolve().parents[2] / "data" / "seed" / "hostels.json"
    try:
        data = json.loads(hostels_path.read_text(encoding="utf-8"))
        for h in data["hostels"]:
            if h["hostel_id"] == rec.hostel:
                return h["gate_point"]
    except (FileNotFoundError, KeyError, json.JSONDecodeError):
        pass
    return f"{rec.hostel} Gate"


# --------------------------------------------------------------------------
# Build the pooled cart (same restaurant as the anchor's proposal)
# --------------------------------------------------------------------------

async def _build_pool_cart(
    mcp: SwiggyMCPClient, store: MemoryStore, anchor: CircleRecord, addr_id: str,
) -> None:
    """Put the pool's combined items into the MCP cart before placing.

    A Swiggy cart is single-restaurant, so every circle in the pool whose
    proposal is at the SAME restaurant as the anchor's is merged into one
    cart (items with the same name and price add up). Circles pooled around a
    different restaurant would need their own order and are left out here.
    No-op when the anchor has no usable proposal (legacy callers that already
    built a cart themselves).
    """
    proposal = anchor.proposal
    if proposal is None or proposal.status == ProposalStatus.NO_FIT or not proposal.restaurant_id:
        return
    circles = store.find_circles_by_pool(anchor.pool_id) if anchor.pool_id else [anchor]
    merged: dict = {}
    for c in circles or [anchor]:
        p = c.proposal
        if p is None or p.status == ProposalStatus.NO_FIT:
            continue
        if p.restaurant_id != proposal.restaurant_id:
            continue
        for it in p.items:
            key = (it.name, it.price)
            merged[key] = merged.get(key, 0) + it.quantity
    menu = await mcp.get_restaurant_menu(addr_id, proposal.restaurant_id)
    id_by_name_price = {}
    for cat in menu.get("categories", []):
        for mi in cat.get("items", []):
            id_by_name_price[(mi["name"], int(mi["price"]))] = mi["id"]
    cart_items = [
        {"menu_item_id": id_by_name_price[k], "quantity": qty}
        for k, qty in merged.items() if k in id_by_name_price
    ]
    if not cart_items:
        raise SwiggyMCPError("Couldn't map proposal items to menu items.")
    await mcp.update_food_cart(addr_id, proposal.restaurant_id, proposal.restaurant, cart_items)


# --------------------------------------------------------------------------
# POST /orders/{pool_id}/place
# --------------------------------------------------------------------------

@router.post("/orders/{pool_id}/place", response_model=PlaceAck, status_code=status.HTTP_201_CREATED)
async def place_order(
    pool_id: str,
    store: MemoryStore = Depends(get_store),
    mcp: SwiggyMCPClient = Depends(get_mcp_client),
) -> PlaceAck:
    """Place the order for a pool (or a solo circle) via the Swiggy MCP client.

    ``pool_id`` resolves to the pool's anchor circle (the member with the
    proposal). In seed mode this consumes the cart built by
    ``update_food_cart`` for the anchor's address; in live mode it calls
    Swiggy's ``place_food_order``. A raw circle_id is also accepted for
    backward compatibility.
    """
    anchor = _resolve_anchor(pool_id, store)

    if mcp.is_live and not get_settings().swiggy_allow_live_orders:
        raise bad_request(
            "live_orders_disabled",
            "MCP_MODE=live would place a REAL cash-on-delivery order. Set "
            "SWIGGY_ALLOW_LIVE_ORDERS=true (and use a test address + minimal "
            "cart) if you really mean to.",
        )
    # Resolve the delivery address id for this circle's hostel.
    try:
        addresses = await mcp.get_addresses()
        addr_id = addresses["resolution"]["defaultAddressId"]
    except (KeyError, IndexError):
        raise bad_request("no_address", "Could not resolve a delivery address for this circle.")

    try:
        await _build_pool_cart(mcp, store, anchor, addr_id)
        result = await mcp.place_food_order(addr_id, payment_method="Cash")
    except SwiggyMCPError as e:
        raise bad_request("place_failed", str(e))

    order_id = result.get("order_id") or result.get("orderId") or ""
    if not order_id:
        raise bad_request("place_failed", "Swiggy returned no order id.")

    # Seed mode: remember the gate hand-off so the tracking screen can show it.
    if not mcp.is_live and isinstance(result, dict):
        result["gatePoint"] = _gate_point_for_circle(anchor.circle_id, store)

    return PlaceAck(
        order_id=order_id,
        pool_id=pool_id,
        status="placed",
        mode=OrderMode(mcp.mode_label),
    )


# --------------------------------------------------------------------------
# GET /orders/{order_id}/track
# --------------------------------------------------------------------------

@router.get("/orders/{order_id}/track", response_model=TrackTimeline)
async def track_order(
    order_id: str,
    store: MemoryStore = Depends(get_store),
    mcp: SwiggyMCPClient = Depends(get_mcp_client),
) -> TrackTimeline:
    """Status timeline for the tracking screen.

    In seed mode returns a deterministic 5-stage timeline (placed → accepted
    → preparing → picked_up → delivered_at_gate) seeded from the order's
    placement time. In live mode polls Swiggy's ``track_food_order`` (no
    faster than every 10s — enforced by the caller, not here).
    """
    try:
        result = await mcp.track_food_order(order_id)
    except SwiggyMCPError as e:
        raise bad_request("track_failed", str(e))

    # Mock mode returns the TrackTimeline shape verbatim — pass it through.
    if "current_stage" in result:
        # Ensure mode reflects the active backend, not the frozen mock.
        result["mode"] = mcp.mode_label
        return TrackTimeline(**result)

    # Seed / live: normalize the Swiggy-shaped {orders: [...]} response.
    orders = result.get("orders", [])
    if not orders:
        raise not_found("order", order_id)
    o = orders[0]

    # Build a deterministic timeline in seed mode; in live mode the upstream
    # status string maps to our TripStage enum.
    raw_status = (o.get("orderStatus") or "placed").lower()
    stage = _map_stage(raw_status)
    eta_text = o.get("etaText", "35-45 min")
    eta_min = _parse_eta_min(eta_text)

    events = _build_events(stage, eta_min)

    # Gate point: try to recover from the order's circle; fall back to a label.
    gate_point = o.get("gatePoint") or "Hostel Gate"

    return TrackTimeline(
        order_id=order_id,
        current_stage=stage,
        eta_min=eta_min,
        rider_label=o.get("riderLabel"),
        gate_point=gate_point,
        events=events,
        mode=OrderMode(mcp.mode_label),
    )


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

def _map_stage(raw: str) -> TripStage:
    """Map a Swiggy orderStatus string to our TripStage enum."""
    raw = raw.lower()
    if "deliver" in raw:
        return TripStage.DELIVERED_AT_GATE
    if "pick" in raw or "rider" in raw or "on_the_way" in raw:
        return TripStage.PICKED_UP
    if "prepar" in raw or "kitchen" in raw:
        return TripStage.PREPARING
    if "accept" in raw or "confirm" in raw:
        return TripStage.ACCEPTED
    return TripStage.PLACED


def _parse_eta_min(eta_text: str) -> int:
    """Pull the first integer out of an ETA string like '35-45 min'."""
    import re

    m = re.search(r"\d+", eta_text or "")
    return int(m.group()) if m else 35


# ETA (minutes to delivery) at each of the five stages for a typical order.
_STAGE_ETA = [32, 26, 18, 8, 0]


def _build_events(current: TripStage, eta_min: int) -> list[TrackEvent]:
    """Build the 5-stage timeline up to and including ``current``.

    Deterministic timestamps relative to 'now' so the tracking screen always
    shows a sensible progression in seed mode.
    """
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)
    order = list(TripStage)
    idx = order.index(current)
    # Each prior stage happened 5 min apart, leading up to now.
    events = []
    for i, stage in enumerate(order):
        if i > idx:
            break
        offset = (idx - i) * 5  # minutes ago
        occurred = now - timedelta(minutes=offset) if offset > 0 else now
        events.append(TrackEvent(
            stage=stage,
            label=_stage_label(stage),
            eta_min=max(0, _STAGE_ETA[i] + (eta_min - _STAGE_ETA[idx])),
            occurred_at=occurred.isoformat(),
        ))
    return events


def _stage_label(stage: TripStage) -> str:
    return {
        TripStage.PLACED: "Order placed",
        TripStage.ACCEPTED: "Restaurant accepted",
        TripStage.PREPARING: "Preparing your food",
        TripStage.PICKED_UP: "Rider picked up",
        TripStage.DELIVERED_AT_GATE: "Delivered at gate",
    }[stage]
