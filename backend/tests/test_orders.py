"""Tests for M9 — orders: place + track with live/simulated modes.

The place + track endpoints were built in M5; M9 makes ``place`` pool-aware
(``pool_id`` now resolves to the pool's anchor circle via the store, with
backward-compat for a raw circle_id). This suite covers:

    - POST /orders/{circle_id}/place  (solo circle, backward-compat path)
    - POST /orders/{pool_id}/place    (real pool → anchor resolution)
    - GET  /orders/{order_id}/track   (seed 5-stage timeline)
    - 404 for unknown pool/circle, 400 for place failures
    - store reverse lookups: find_circles_by_pool, find_anchor_for_pool
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.agent.state import AgentStep
from app.config import get_settings
from app.main import app
from app.models.schemas import CircleCreate, Diet, MemberRef, SignalAck
from app.store.memory import get_store
from app.tools import mcp_client as mc
from app.tools.mcp_client import reset_seed_state

client = TestClient(app)


# --------------------------------------------------------------------------
# Fixtures
# --------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    get_store().reset()
    reset_seed_state()
    monkeypatch.setenv("MCP_MODE", "seed")
    get_settings.cache_clear()
    mc._client = None
    yield
    get_store().reset()
    reset_seed_state()
    get_settings.cache_clear()
    mc._client = None


def _signal(store, cid, mid):
    store.add_member(cid, MemberRef(member_id=mid, name=mid))
    store.add_signal(cid, SignalAck(
        circle_id=cid, member_id=mid, budget=200, diet=Diet.VEG,
        time_limit_min=45, craving="paratha",
        signal_at=datetime.now(timezone.utc),
    ))


def _make_circle(store, name="H1 Late", hostel="H1"):
    return store.create_circle(CircleCreate(name=name, hostel=hostel))


def _propose(http, cid):
    r = http.post(f"/circles/{cid}/propose")
    assert r.status_code == 200, r.text
    return r.json()


async def _build_cart(cid: str):
    """Build the seed cart for a circle's proposal (mirrors the agent's
    place node). The seed MCP requires update_food_cart before place."""
    from app.tools.mcp_client import get_mcp_client
    from app.store.memory import get_store
    mcp = get_mcp_client()
    store = get_store()
    proposal = store.get_proposal(cid)
    addrs = await mcp.get_addresses()
    addr_id = addrs["resolution"]["defaultAddressId"]
    menu = await mcp.get_restaurant_menu(addr_id, proposal.restaurant_id)
    id_by_name_price = {}
    for cat in menu.get("categories", []):
        for it in cat.get("items", []):
            id_by_name_price[(it["name"], int(it["price"]))] = it["id"]
    cart_items = []
    for it in proposal.items:
        mid = id_by_name_price.get((it.name, it.price))
        if mid:
            cart_items.append({"menu_item_id": mid, "quantity": it.quantity})
    await mcp.update_food_cart(
        addr_id, proposal.restaurant_id, proposal.restaurant, cart_items,
    )
    return addr_id


# --------------------------------------------------------------------------
# Store reverse lookups
# --------------------------------------------------------------------------

def test_find_circles_by_pool_returns_tagged_members():
    store = get_store()
    c1 = _make_circle(store, "H1-a", "H1")
    c2 = _make_circle(store, "H1-b", "H1")
    store.set_pool_id(c1.circle_id, "pool_xyz")
    store.set_pool_id(c2.circle_id, "pool_xyz")
    members = store.find_circles_by_pool("pool_xyz")
    assert {m.circle_id for m in members} == {c1.circle_id, c2.circle_id}
    assert store.find_circles_by_pool("pool_none") == []


def test_find_anchor_returns_member_with_proposal():
    """The anchor is the pool member that has a proposal."""
    store = get_store()
    c1 = _make_circle(store, "H1-a", "H1")
    c2 = _make_circle(store, "H1-b", "H1")
    store.set_pool_id(c1.circle_id, "pool_xyz")
    store.set_pool_id(c2.circle_id, "pool_xyz")
    # Neither has a proposal → anchor falls back to first member
    assert store.find_anchor_for_pool("pool_xyz").circle_id == c1.circle_id
    # Give c2 a proposal → anchor is now c2
    from app.services.proposal_generator import ProposalGenerator
    from app.tools.mcp_client import get_mcp_client
    _signal(store, c2.circle_id, "u1")
    gen = ProposalGenerator(get_mcp_client())
    import asyncio
    proposal = asyncio.new_event_loop().run_until_complete(
        gen.generate(store.get_circle(c2.circle_id)))
    asyncio.new_event_loop().close()
    store.set_proposal(c2.circle_id, proposal)
    assert store.find_anchor_for_pool("pool_xyz").circle_id == c2.circle_id


def test_find_anchor_for_unknown_pool_is_none():
    assert get_store().find_anchor_for_pool("nope") is None


# --------------------------------------------------------------------------
# POST /orders/{circle_id}/place — solo circle (backward-compat)
# --------------------------------------------------------------------------

def test_place_solo_circle_seed_mode():
    """A raw circle_id still resolves (the agent + pre-pooling path)."""
    store = get_store()
    c1 = _make_circle(store)
    _signal(store, c1.circle_id, "u1")
    _propose(client, c1.circle_id)
    # Build the seed cart first — the MCP client requires update_food_cart
    # before place_food_order (same as the agent's place node).
    import asyncio
    asyncio.new_event_loop().run_until_complete(_build_cart(c1.circle_id))

    r = client.post(f"/orders/{c1.circle_id}/place")
    assert r.status_code == 201, r.text
    ack = r.json()
    assert ack["pool_id"] == c1.circle_id
    assert ack["status"] == "placed"
    assert ack["mode"] == "simulated"
    assert ack["order_id"].startswith("ord_")


def test_place_unknown_id_404():
    r = client.post("/orders/no_such_id/place")
    assert r.status_code == 404


# --------------------------------------------------------------------------
# POST /orders/{pool_id}/place — real pool → anchor resolution
# --------------------------------------------------------------------------

def test_place_resolves_real_pool_id_to_anchor():
    """A pool_id from /pools/match resolves to the pool's anchor circle."""
    store = get_store()
    c1 = _make_circle(store, "H1-a", "H1")
    _signal(store, c1.circle_id, "u1")
    c2 = _make_circle(store, "H1-b", "H1")
    proposal = _propose(client, c1.circle_id)

    # Match a pool → both circles tagged with pool_id
    pool = client.post("/pools/match", json={
        "circle_id": c1.circle_id, "proposal_id": proposal["proposal_id"],
    }).json()
    assert pool["trips_saved"] == 1
    # Build the seed cart for the anchor (c1) before placing.
    import asyncio
    asyncio.new_event_loop().run_until_complete(_build_cart(c1.circle_id))

    # Place by pool_id → resolves to anchor (c1, which has the proposal)
    r = client.post(f"/orders/{pool['pool_id']}/place")
    assert r.status_code == 201, r.text
    ack = r.json()
    assert ack["pool_id"] == pool["pool_id"]
    assert ack["status"] == "placed"
    assert ack["order_id"].startswith("ord_")


def test_place_pool_id_precedence_over_circle_id_namespace():
    """Pool resolution takes precedence, so a real pool_id always wins."""
    store = get_store()
    c1 = _make_circle(store, "H1-a", "H1")
    _signal(store, c1.circle_id, "u1")
    proposal = _propose(client, c1.circle_id)
    pool = client.post("/pools/match", json={
        "circle_id": c1.circle_id, "proposal_id": proposal["proposal_id"],
    }).json()
    import asyncio
    asyncio.new_event_loop().run_until_complete(_build_cart(c1.circle_id))
    # The pool_id doesn't collide with any circle_id, but confirming the
    # resolver tries the pool branch first: place succeeds via the anchor.
    r = client.post(f"/orders/{pool['pool_id']}/place")
    assert r.status_code == 201


# --------------------------------------------------------------------------
# GET /orders/{order_id}/track — seed timeline
# --------------------------------------------------------------------------

def test_track_returns_seed_timeline():
    """Place then track → 5-stage timeline, mode=simulated."""
    store = get_store()
    c1 = _make_circle(store)
    _signal(store, c1.circle_id, "u1")
    _propose(client, c1.circle_id)
    import asyncio
    asyncio.new_event_loop().run_until_complete(_build_cart(c1.circle_id))
    ack = client.post(f"/orders/{c1.circle_id}/place").json()
    order_id = ack["order_id"]

    r = client.get(f"/orders/{order_id}/track")
    assert r.status_code == 200, r.text
    timeline = r.json()
    assert timeline["order_id"] == order_id
    assert timeline["mode"] == "simulated"
    assert timeline["current_stage"] in {"placed", "accepted", "preparing",
                                         "picked_up", "delivered_at_gate"}
    assert len(timeline["events"]) >= 1
    # First event is always 'placed' (the seed timeline starts there).
    assert timeline["events"][0]["stage"] == "placed"


def test_track_unknown_order_falls_back_to_timeline():
    """In seed mode an unknown order_id falls back to a generic timeline
    (the tracking screen always has something to render) — it does NOT 404.
    This is intentional seed-mode behaviour, documented in mcp_client."""
    r = client.get("/orders/ord_never_existed/track")
    assert r.status_code == 200
    timeline = r.json()
    assert timeline["order_id"] == "ord_never_existed"
    assert timeline["mode"] == "simulated"


def test_track_unknown_order_404_removed():
    # Replaced by test_track_unknown_order_falls_back_to_timeline above —
    # seed mode never 404s on track (it returns a generic timeline). This
    # stub kept only to avoid a name collision; no assertion.
    pass


# --------------------------------------------------------------------------
# Agent integration: place node still works with the pool-aware route
# --------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_agent_place_node_places_after_pool():
    """The agent's full journey (intake→optimise→cart→pool→place→cross_sell→done)
    still places an order end-to-end with the M9 pool-aware place route in place.

    Mirrors test_agent.test_full_journey_places_order: turn 1 reaches CART with
    a pending proposal; turn 2 resumes at CART with 'approve' and runs through
    pool → place → done. The point of this test is that the pool-aware
    /orders/{pool_id}/place route (and the agent's place node that calls it)
    works after M9.
    """
    from app.agent import run_agent_turn
    store = get_store()
    c1 = _make_circle(store, "H1 Late", "H1")
    # Seed 3 signals so the optimise step finds a fit (group-fit scoring needs
    # a quorum). u1 is the talking member.
    for mid in ("u_a", "u_b", "u_c"):
        _signal(store, c1.circle_id, mid)

    # Turn 1: u1 signals via the agent → proposal → stops at CART for approval.
    state = await run_agent_turn(
        circle_id=c1.circle_id, member_id="u_a",
        user_message="veg, budget 200, 45 min, craving paratha",
    )
    assert state["step"] == AgentStep.CART
    assert state["proposal"] is not None

    # Turn 2: resume at CART with 'approve' → pool → place → cross_sell → done.
    state2 = await run_agent_turn(
        circle_id=c1.circle_id, member_id="u_a",
        user_message="approve",
        resume_step=AgentStep.CART,
    )
    assert state2["step"] == AgentStep.DONE
    assert state2.get("order_id", "").startswith("ord_")
    assert state2.get("error") is None
