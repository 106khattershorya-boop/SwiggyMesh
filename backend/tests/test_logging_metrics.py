"""Tests for Sun-13 work: structured logging + metrics counter, and the
parameterized economics model (delivery_fee / co2_per_trip overrides).

Covers:
    - GET /metrics returns the counter snapshot shape.
    - business counters increment on circles_created, signals_received,
      proposals_generated, pool_matches, trips_saved, orders_placed,
      cross_sells_suggested.
    - GET /circles/{id}/economics accepts ?delivery_fee= and ?co2_per_trip=
      query params and re-runs the model on the overridden constants.
    - default behaviour (no params) is unchanged — uses module constants.
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.logging_config import metrics, reset_metrics
from app.main import app
from app.models.schemas import CircleCreate, Diet, MemberRef, SignalAck
from app.services.economics import CO2_KG_PER_TRIP, DELIVERY_FEE, EconomicsCalculator
from app.store.memory import get_store
from app.tools import mcp_client as mc
from app.tools.mcp_client import reset_seed_state

client = TestClient(app)


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    get_store().reset()
    reset_seed_state()
    reset_metrics()
    monkeypatch.setenv("MCP_MODE", "seed")
    get_settings.cache_clear()
    mc._client = None
    yield
    get_store().reset()
    reset_seed_state()
    reset_metrics()
    get_settings.cache_clear()
    mc._client = None


def _make_circle(hostel="H1", n=1):
    store = get_store()
    rec = store.create_circle(CircleCreate(name=f"{hostel} circle", hostel=hostel))
    for i in range(1, n + 1):
        store.add_member(rec.circle_id, MemberRef(member_id=f"u{i}", name=f"u{i}"))
        store.add_signal(rec.circle_id, SignalAck(
            circle_id=rec.circle_id, member_id=f"u{i}", budget=200, diet=Diet.VEG,
            time_limit_min=45, craving="paratha",
            signal_at=datetime.now(timezone.utc),
        ))
    return rec


def _give_proposal(cid):
    from app.services.proposal_generator import ProposalGenerator
    from app.tools.mcp_client import get_mcp_client
    import asyncio
    gen = ProposalGenerator(get_mcp_client())
    loop = asyncio.new_event_loop()
    try:
        p = loop.run_until_complete(gen.generate(get_store().get_circle(cid)))
    finally:
        loop.close()
    get_store().set_proposal(cid, p)
    return p


# --------------------------------------------------------------------------
# /metrics endpoint
# --------------------------------------------------------------------------

def test_metrics_endpoint_returns_snapshot_shape():
    r = client.get("/metrics")
    assert r.status_code == 200
    body = r.json()
    assert "uptime_seconds" in body
    assert "counters" in body
    for name in ("proposals_generated", "pool_matches", "trips_saved",
                 "orders_placed", "cross_sells_suggested",
                 "circles_created", "signals_received"):
        assert name in body["counters"]


def test_metrics_in_openapi():
    schema = client.get("/openapi.json").json()
    assert "/metrics" in schema["paths"]


# --------------------------------------------------------------------------
# Counter increments through the real HTTP flow
# --------------------------------------------------------------------------

def test_counter_increments_on_circle_create_and_signal():
    assert metrics().snapshot()["counters"]["circles_created"] == 0
    r = client.post("/circles", json={"name": "H1", "hostel": "H1"})
    assert r.status_code == 201
    cid = r.json()["circle_id"]
    assert metrics().snapshot()["counters"]["circles_created"] == 1

    assert metrics().snapshot()["counters"]["signals_received"] == 0
    r = client.post(f"/circles/{cid}/signal", json={
        "member_id": "u1", "budget": 200, "diet": "veg",
        "time_limit_min": 45, "craving": "paratha",
    })
    assert r.status_code == 200
    assert metrics().snapshot()["counters"]["signals_received"] == 1


def test_counter_increments_on_propose_and_pool_and_place():
    # Two circles in H1 so a pool of two forms.
    c1 = client.post("/circles", json={"name": "H1-a", "hostel": "H1"}).json()
    c2 = client.post("/circles", json={"name": "H1-b", "hostel": "H1"}).json()
    for c in (c1, c2):
        client.post(f"/circles/{c['circle_id']}/signal", json={
            "member_id": "u1", "budget": 200, "diet": "veg",
            "time_limit_min": 45, "craving": "paratha",
        })
    p1 = client.post(f"/circles/{c1['circle_id']}/propose").json()
    client.post(f"/circles/{c2['circle_id']}/propose")

    snap = metrics().snapshot()["counters"]
    assert snap["proposals_generated"] == 2

    pool = client.post("/pools/match", json={
        "circle_id": c1["circle_id"], "proposal_id": p1["proposal_id"],
    }).json()
    snap = metrics().snapshot()["counters"]
    assert snap["pool_matches"] == 1
    assert snap["trips_saved"] == pool["trips_saved"]

    # Seed mode requires the cart to be built before place (mirrors the
    # agent's place node — see tests/test_orders.py::_build_cart).
    import asyncio
    from app.tools.mcp_client import get_mcp_client
    store = get_store()
    anchor = store.find_anchor_for_pool(pool["pool_id"])
    proposal = store.get_proposal(anchor.circle_id)
    mcp = get_mcp_client()

    async def _build():
        addresses = await mcp.get_addresses()
        addr_id = addresses["resolution"]["defaultAddressId"]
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
    asyncio.new_event_loop().run_until_complete(_build())

    placed = client.post(f"/orders/{pool['pool_id']}/place")
    assert placed.status_code == 201, placed.text
    snap = metrics().snapshot()["counters"]
    assert snap["orders_placed"] == 1


def test_counter_increments_on_cross_sell():
    c = client.post("/circles", json={"name": "H1", "hostel": "H1"}).json()
    client.post(f"/circles/{c['circle_id']}/signal", json={
        "member_id": "u1", "budget": 200, "diet": "veg",
        "time_limit_min": 45, "craving": "paratha",
    })
    r = client.get(f"/suggestions/{c['circle_id']}")
    assert r.status_code == 200
    assert metrics().snapshot()["counters"]["cross_sells_suggested"] == 1


# --------------------------------------------------------------------------
# Parameterized economics (Sun 13: real survey/experiment inputs)
# --------------------------------------------------------------------------

def test_economics_default_uses_module_constants():
    c = _make_circle(n=6)
    _give_proposal(c.circle_id)
    econ = EconomicsCalculator(get_store()).calculate(c.circle_id)
    assert econ.delivery_fee == DELIVERY_FEE
    assert econ.co2_kg_saved == round(5 * CO2_KG_PER_TRIP, 1)


def test_economics_accepts_delivery_fee_override():
    c = _make_circle(n=6)
    _give_proposal(c.circle_id)
    # A real survey might measure the campus delivery fee at ₹38.
    econ = EconomicsCalculator(get_store(), delivery_fee=38).calculate(c.circle_id)
    assert econ.delivery_fee == 38
    assert econ.delivery_fees_saved == 5 * 38
    # The module constant is untouched.
    assert DELIVERY_FEE == 45


def test_economics_accepts_co2_override():
    c = _make_circle(n=6)
    _give_proposal(c.circle_id)
    econ = EconomicsCalculator(get_store(), co2_per_trip=0.42).calculate(c.circle_id)
    assert econ.co2_kg_saved == round(5 * 0.42, 1)
    assert CO2_KG_PER_TRIP == 0.5  # default untouched


def test_http_economics_accepts_query_param_overrides():
    c = _make_circle(n=6)
    _give_proposal(c.circle_id)
    r = client.get(f"/circles/{c.circle_id}/economics?delivery_fee=38&co2_per_trip=0.42")
    assert r.status_code == 200
    body = r.json()
    assert body["delivery_fee"] == 38
    assert body["delivery_fees_saved"] == 5 * 38
    assert body["co2_kg_saved"] == round(5 * 0.42, 1)


def test_http_economics_default_unchanged_without_params():
    c = _make_circle(n=6)
    _give_proposal(c.circle_id)
    r = client.get(f"/circles/{c.circle_id}/economics")
    assert r.status_code == 200
    body = r.json()
    assert body["delivery_fee"] == DELIVERY_FEE
    assert body["co2_kg_saved"] == round(5 * CO2_KG_PER_TRIP, 1)
