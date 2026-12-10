"""Tests for M12 — pool economics model (slide 4).

Covers the EconomicsCalculator and GET /circles/{circle_id}/economics:
    - solo vs pooled cost/head maths (delivery fee amortisation)
    - saving_per_head and saving_pct
    - delivery_fees_saved = trips_saved × DELIVERY_FEE
    - co2_kg_saved = trips_saved × 0.5
    - solo (no pool) view: trips_saved=0, pooled==solo for a 1-member circle
    - pooled view uses the pool's full member_count + summed food total
    - headline string is human-readable
    - 404 for unknown circle
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import app
from app.models.schemas import CircleCreate, Diet, MemberRef, SignalAck
from app.services.economics import CO2_KG_PER_TRIP, DELIVERY_FEE, EconomicsCalculator
from app.store.memory import get_store
from app.tools import mcp_client as mc
from app.tools.mcp_client import reset_seed_state
from datetime import datetime, timezone

client = TestClient(app)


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


def _signal(store, cid, mid, budget=200):
    store.add_member(cid, MemberRef(member_id=mid, name=mid))
    store.add_signal(cid, SignalAck(
        circle_id=cid, member_id=mid, budget=budget, diet=Diet.VEG,
        time_limit_min=45, craving="paratha",
        signal_at=datetime.now(timezone.utc),
    ))


def _make_circle(store, hostel="H1", n=1):
    rec = store.create_circle(CircleCreate(name=f"{hostel} circle", hostel=hostel))
    for i in range(1, n + 1):
        _signal(store, rec.circle_id, f"u{i}")
    return rec


def _give_proposal(store, cid):
    from app.services.proposal_generator import ProposalGenerator
    from app.tools.mcp_client import get_mcp_client
    import asyncio
    gen = ProposalGenerator(get_mcp_client())
    loop = asyncio.new_event_loop()
    try:
        p = loop.run_until_complete(gen.generate(store.get_circle(cid)))
    finally:
        loop.close()
    store.set_proposal(cid, p)
    return p


# --------------------------------------------------------------------------
# Constants
# --------------------------------------------------------------------------

def test_constants_are_the_documented_assumptions():
    # ₹45 matches the build plan's canonical 6-order worked example
    # (6 × ₹45 = ₹270 → 1 pooled ₹45 delivery → ₹225 saved = 5 × ₹45).
    assert DELIVERY_FEE == 45
    assert CO2_KG_PER_TRIP == 0.5


# --------------------------------------------------------------------------
# Solo (no pool) economics
# --------------------------------------------------------------------------

def test_solo_single_member_has_zero_saving():
    """A solo circle (1 member, not pooled) saves nothing: pooled==solo."""
    store = get_store()
    c = _make_circle(store, n=1)
    p = _give_proposal(store, c.circle_id)
    econ = EconomicsCalculator(store).calculate(c.circle_id)
    assert econ.member_count == 1
    assert econ.trips_saved == 0
    assert econ.solo_cost_per_head == econ.pooled_cost_per_head
    assert econ.saving_per_head == 0
    assert econ.saving_pct == 0.0
    assert econ.delivery_fees_saved == 0
    assert econ.co2_kg_saved == 0.0
    assert econ.food_total == p.total


def test_solo_multi_member_shows_potential_saving():
    """A 6-member circle NOT YET pooled: trips_saved=5, shows the saving they'd
    get by pooling (the pitch). pooled_per_head < solo_per_head."""
    store = get_store()
    c = _make_circle(store, n=6)
    p = _give_proposal(store, c.circle_id)
    econ = EconomicsCalculator(store).calculate(c.circle_id)
    assert econ.member_count == 6
    assert econ.trips_saved == 5
    # solo = (food + 6×40)/6 ; pooled = (food + 40)/6
    assert econ.solo_cost_per_head == (p.total + 6 * DELIVERY_FEE) // 6
    assert econ.pooled_cost_per_head == (p.total + DELIVERY_FEE) // 6
    assert econ.saving_per_head == econ.solo_cost_per_head - econ.pooled_cost_per_head
    assert econ.saving_per_head > 0
    assert econ.delivery_fees_saved == 5 * DELIVERY_FEE
    assert econ.co2_kg_saved == 5 * CO2_KG_PER_TRIP


# --------------------------------------------------------------------------
# Pooled economics
# --------------------------------------------------------------------------

def test_pooled_uses_full_pool_member_count_and_summed_food():
    """After /pools/match, economics uses the pool's total members + summed
    food across all pooled circles."""
    store = get_store()
    c1 = _make_circle(store, "H1", n=3)
    c2 = _make_circle(store, "H1", n=2)
    p1 = _give_proposal(store, c1.circle_id)
    p2 = _give_proposal(store, c2.circle_id)
    # Match pool on c1
    from app.services.pooling import PoolMatcher
    PoolMatcher(store).match(c1.circle_id, p1.proposal_id)

    econ = EconomicsCalculator(store).calculate(c1.circle_id)
    assert econ.pool_id is not None
    assert econ.member_count == 5  # 3 + 2
    assert econ.trips_saved == 4
    assert econ.food_total == p1.total + p2.total
    assert econ.delivery_fees_saved == 4 * DELIVERY_FEE


def test_saving_pct_is_a_fraction_between_zero_and_one():
    store = get_store()
    c = _make_circle(store, n=6)
    _give_proposal(store, c.circle_id)
    econ = EconomicsCalculator(store).calculate(c.circle_id)
    assert 0.0 <= econ.saving_pct <= 1.0
    assert econ.saving_pct == round(econ.saving_per_head / econ.solo_cost_per_head, 3)


def test_headline_is_human_readable_and_mentions_saving():
    store = get_store()
    c = _make_circle(store, n=6)
    _give_proposal(store, c.circle_id)
    econ = EconomicsCalculator(store).calculate(c.circle_id)
    assert "Pool" in econ.headline
    assert "₹" in econ.headline
    assert "trip" in econ.headline
    assert "CO" in econ.headline


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------

def test_http_economics_solo():
    c = _make_circle(get_store(), n=4)
    _give_proposal(get_store(), c.circle_id)
    r = client.get(f"/circles/{c.circle_id}/economics")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["circle_id"] == c.circle_id
    assert body["member_count"] == 4
    assert body["trips_saved"] == 3
    assert body["solo_cost_per_head"] >= body["pooled_cost_per_head"]


def test_http_economics_unknown_circle_404():
    r = client.get("/circles/no_such/economics")
    assert r.status_code == 404


def test_http_economics_in_openapi():
    """The economics endpoint is in the OpenAPI contract."""
    schema = client.get("/openapi.json").json()
    assert "/circles/{circle_id}/economics" in schema["paths"]
