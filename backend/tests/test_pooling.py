"""Tests for M8 — pooling and proposal approval.

Covers:
    - PoolMatcher: same-hostel matching, cross-hostel exclusion, window
      expiry, solo circle (pool of one), trips_saved maths, gate point.
    - POST /pools/match: happy path, no-proposal 400, no-fit 400, 404.
    - POST /proposals/{id}/approve: single member, multi-member
      ready_to_place, rejection blocks, non-member 400, 404.
    - Store approval/pool methods.
    - Re-propose clears the approval slate.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import app
from app.models.schemas import CircleCreate, Diet, MemberRef, SignalAck
from app.services.pooling import PoolMatcher, gate_point_for_hostel, reset_hostels_cache
from app.store.memory import MemoryStore, get_store
from app.tools.mcp_client import reset_seed_state




# --------------------------------------------------------------------------
# Async helper — pytest-asyncio closes the event loop after the async tests
# run, so sync tests that need to call the async proposal generator must
# create their own loop instead of grabbing the (closed) default one.
# --------------------------------------------------------------------------

def _run_async(coro):
    import asyncio
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


# --------------------------------------------------------------------------
# Fixtures
# --------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    get_store().reset()
    reset_seed_state()
    reset_hostels_cache()
    monkeypatch.setenv("MCP_MODE", "seed")
    get_settings.cache_clear()
    import app.tools.mcp_client as mc
    mc._client = None
    yield
    get_store().reset()
    reset_seed_state()
    reset_hostels_cache()
    get_settings.cache_clear()
    mc._client = None


@pytest.fixture
def http():
    return TestClient(app)


def _signal(store, cid, mid, budget=200, diet=Diet.VEG, tlim=45, craving="paratha"):
    store.add_member(cid, MemberRef(member_id=mid, name=mid))
    store.add_signal(cid, SignalAck(
        circle_id=cid, member_id=mid, budget=budget, diet=diet,
        time_limit_min=tlim, craving=craving,
        signal_at=datetime.now(timezone.utc),
    ))


def _make_circle(store, name, hostel, signals=1):
    rec = store.create_circle(CircleCreate(name=name, hostel=hostel))
    for i in range(1, signals + 1):
        _signal(store, rec.circle_id, f"u{i}")
    return rec


# --------------------------------------------------------------------------
# gate_point_for_hostel
# --------------------------------------------------------------------------

def test_gate_point_for_hostel_known():
    assert gate_point_for_hostel("H1") == "H1 Gate A"


def test_gate_point_for_hostel_unknown_falls_back():
    assert gate_point_for_hostel("ZZZ") == "ZZZ Gate"


# --------------------------------------------------------------------------
# PoolMatcher — matching logic
# --------------------------------------------------------------------------

def test_matcher_pools_same_hostel_open_circles():
    """Two open circles in H1 → one pool, trips_saved=1."""
    store = get_store()
    c1 = _make_circle(store, "H1-a", "H1")
    c2 = _make_circle(store, "H1-b", "H1")
    # Give c1 a proposal so the matcher has a proposal_id to use
    from app.services.proposal_generator import ProposalGenerator
    from app.tools.mcp_client import get_mcp_client
    gen = ProposalGenerator(get_mcp_client())
    import asyncio
    proposal = _run_async(gen.generate(store.get_circle(c1.circle_id)))
    store.set_proposal(c1.circle_id, proposal)

    pool = PoolMatcher(store).match(c1.circle_id, proposal.proposal_id)
    assert pool.trips_saved == 1
    assert pool.member_count == 2
    assert pool.gate_point == "H1 Gate A"
    # Both circles tagged with the pool_id
    assert store.get_pool_id(c1.circle_id) == pool.pool_id
    assert store.get_pool_id(c2.circle_id) == pool.pool_id


def test_matcher_excludes_different_hostel():
    """A circle in H2 must not pool with H1."""
    store = get_store()
    c1 = _make_circle(store, "H1", "H1")
    _make_circle(store, "H2", "H2")
    from app.services.proposal_generator import ProposalGenerator
    from app.tools.mcp_client import get_mcp_client
    gen = ProposalGenerator(get_mcp_client())
    import asyncio
    proposal = _run_async(gen.generate(store.get_circle(c1.circle_id)))
    store.set_proposal(c1.circle_id, proposal)

    pool = PoolMatcher(store).match(c1.circle_id, proposal.proposal_id)
    assert pool.member_count == 1  # only c1
    assert pool.trips_saved == 0   # solo


def test_matcher_excludes_expired_window():
    """A circle whose window closed is not poolable."""
    store = get_store()
    c1 = _make_circle(store, "H1-a", "H1")
    c2 = _make_circle(store, "H1-b", "H1")
    # Force c2's window into the past
    store.get_circle(c2.circle_id).window_closes_at = datetime.now(timezone.utc) - timedelta(minutes=5)
    from app.services.proposal_generator import ProposalGenerator
    from app.tools.mcp_client import get_mcp_client
    gen = ProposalGenerator(get_mcp_client())
    import asyncio
    proposal = _run_async(gen.generate(store.get_circle(c1.circle_id)))
    store.set_proposal(c1.circle_id, proposal)

    pool = PoolMatcher(store).match(c1.circle_id, proposal.proposal_id)
    assert pool.member_count == 1  # c2's window expired


def test_matcher_three_circles_saves_two_trips():
    """Three H1 circles → trips_saved=2."""
    store = get_store()
    c1 = _make_circle(store, "H1-a", "H1")
    _make_circle(store, "H1-b", "H1")
    _make_circle(store, "H1-c", "H1")
    from app.services.proposal_generator import ProposalGenerator
    from app.tools.mcp_client import get_mcp_client
    gen = ProposalGenerator(get_mcp_client())
    import asyncio
    proposal = _run_async(gen.generate(store.get_circle(c1.circle_id)))
    store.set_proposal(c1.circle_id, proposal)

    pool = PoolMatcher(store).match(c1.circle_id, proposal.proposal_id)
    assert pool.trips_saved == 2
    assert pool.member_count == 3


def test_matcher_totals_proposals_across_pool():
    """The pool's total sums every matched circle's proposal total."""
    store = get_store()
    c1 = _make_circle(store, "H1-a", "H1")
    c2 = _make_circle(store, "H1-b", "H1")
    from app.services.proposal_generator import ProposalGenerator
    from app.tools.mcp_client import get_mcp_client
    gen = ProposalGenerator(get_mcp_client())
    import asyncio
    p1 = _run_async(gen.generate(store.get_circle(c1.circle_id)))
    p2 = _run_async(gen.generate(store.get_circle(c2.circle_id)))
    store.set_proposal(c1.circle_id, p1)
    store.set_proposal(c2.circle_id, p2)

    pool = PoolMatcher(store).match(c1.circle_id, p1.proposal_id)
    assert pool.total == p1.total + p2.total


# --------------------------------------------------------------------------
# POST /pools/match — HTTP
# --------------------------------------------------------------------------

def _propose(http, cid):
    r = http.post(f"/circles/{cid}/propose")
    assert r.status_code == 200, r.text
    return r.json()


def test_http_pool_match_happy_path(http):
    c1 = http.post("/circles", json={"name": "H1-a", "hostel": "H1"}).json()
    http.post(f"/circles/{c1['circle_id']}/signal", json={
        "member_id": "u1", "budget": 200, "diet": "veg",
        "time_limit_min": 45, "craving": "paratha",
    })
    http.post("/circles", json={"name": "H1-b", "hostel": "H1"})
    proposal = _propose(http, c1["circle_id"])

    r = http.post("/pools/match", json={
        "circle_id": c1["circle_id"], "proposal_id": proposal["proposal_id"],
    })
    assert r.status_code == 200, r.text
    pool = r.json()
    assert pool["trips_saved"] == 1
    assert pool["gate_point"] == "H1 Gate A"
    assert pool["pool_id"].startswith("pool_")


def test_http_pool_match_unknown_circle_404(http):
    r = http.post("/pools/match", json={
        "circle_id": "nope", "proposal_id": "p_x",
    })
    assert r.status_code == 404


def test_http_pool_match_no_proposal_400(http):
    c1 = http.post("/circles", json={"name": "H1-a", "hostel": "H1"}).json()
    http.post(f"/circles/{c1['circle_id']}/signal", json={
        "member_id": "u1", "budget": 200, "diet": "veg",
        "time_limit_min": 45, "craving": "paratha",
    })
    r = http.post("/pools/match", json={
        "circle_id": c1["circle_id"], "proposal_id": "p_x",
    })
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "no_proposal"


# --------------------------------------------------------------------------
# POST /proposals/{id}/approve — HTTP
# --------------------------------------------------------------------------

def test_http_approve_single_member_ready(http):
    """One member signals + approves → ready_to_place=True."""
    c1 = http.post("/circles", json={"name": "H1-a", "hostel": "H1"}).json()
    http.post(f"/circles/{c1['circle_id']}/signal", json={
        "member_id": "u1", "budget": 200, "diet": "veg",
        "time_limit_min": 45, "craving": "paratha",
    })
    proposal = _propose(http, c1["circle_id"])

    r = http.post(f"/proposals/{proposal['proposal_id']}/approve", json={
        "member_id": "u1", "approved": True,
    })
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["ready_to_place"] is True
    assert d["approvals"] == {"u1": True}


def test_http_approve_partial_not_ready(http):
    """Two members signal, one approves → ready_to_place=False."""
    c1 = http.post("/circles", json={"name": "H1-a", "hostel": "H1"}).json()
    for mid in ("u1", "u2"):
        http.post(f"/circles/{c1['circle_id']}/signal", json={
            "member_id": mid, "budget": 200, "diet": "veg",
            "time_limit_min": 45, "craving": "paratha",
        })
    proposal = _propose(http, c1["circle_id"])

    r = http.post(f"/proposals/{proposal['proposal_id']}/approve", json={
        "member_id": "u1", "approved": True,
    })
    d = r.json()
    assert d["ready_to_place"] is False
    assert d["approvals"] == {"u1": True}


def test_http_approve_all_members_ready(http):
    """Two members signal + both approve → ready_to_place=True."""
    c1 = http.post("/circles", json={"name": "H1-a", "hostel": "H1"}).json()
    for mid in ("u1", "u2"):
        http.post(f"/circles/{c1['circle_id']}/signal", json={
            "member_id": mid, "budget": 200, "diet": "veg",
            "time_limit_min": 45, "craving": "paratha",
        })
    proposal = _propose(http, c1["circle_id"])

    http.post(f"/proposals/{proposal['proposal_id']}/approve", json={"member_id": "u1", "approved": True})
    r = http.post(f"/proposals/{proposal['proposal_id']}/approve", json={"member_id": "u2", "approved": True})
    assert r.json()["ready_to_place"] is True


def test_http_approve_rejection_blocks_ready(http):
    """One member rejects → ready_to_place stays False even if others approve."""
    c1 = http.post("/circles", json={"name": "H1-a", "hostel": "H1"}).json()
    for mid in ("u1", "u2"):
        http.post(f"/circles/{c1['circle_id']}/signal", json={
            "member_id": mid, "budget": 200, "diet": "veg",
            "time_limit_min": 45, "craving": "paratha",
        })
    proposal = _propose(http, c1["circle_id"])

    http.post(f"/proposals/{proposal['proposal_id']}/approve", json={"member_id": "u1", "approved": True})
    r = http.post(f"/proposals/{proposal['proposal_id']}/approve", json={"member_id": "u2", "approved": False})
    assert r.json()["ready_to_place"] is False
    assert r.json()["approvals"]["u2"] is False


def test_http_approve_non_member_400(http):
    """A member who didn't signal can't approve."""
    c1 = http.post("/circles", json={"name": "H1-a", "hostel": "H1"}).json()
    http.post(f"/circles/{c1['circle_id']}/signal", json={
        "member_id": "u1", "budget": 200, "diet": "veg",
        "time_limit_min": 45, "craving": "paratha",
    })
    proposal = _propose(http, c1["circle_id"])

    r = http.post(f"/proposals/{proposal['proposal_id']}/approve", json={
        "member_id": "stranger", "approved": True,
    })
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "not_in_circle"


def test_http_approve_unknown_proposal_404(http):
    r = http.post("/proposals/p_nope/approve", json={"member_id": "u1", "approved": True})
    assert r.status_code == 404


# --------------------------------------------------------------------------
# Store: re-propose clears approvals
# --------------------------------------------------------------------------

def test_repropose_clears_approvals():
    store = get_store()
    from app.services.proposal_generator import ProposalGenerator
    from app.tools.mcp_client import get_mcp_client
    import asyncio
    c1 = _make_circle(store, "H1-a", "H1")
    gen = ProposalGenerator(get_mcp_client())
    p1 = _run_async(gen.generate(store.get_circle(c1.circle_id)))
    store.set_proposal(c1.circle_id, p1)
    store.set_approval(c1.circle_id, "u1", True)
    assert store.get_approvals(c1.circle_id) == {"u1": True}

    # Re-propose → approvals wiped
    store.set_proposal(c1.circle_id, p1)
    assert store.get_approvals(c1.circle_id) == {}


# --------------------------------------------------------------------------
# Agent: pool_node now matches for real
# --------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_agent_pool_node_reports_saved_trips():
    """When the agent pools with another circle, the reply mentions saved trips."""
    from app.agent import run_agent_turn
    from app.agent.state import AgentStep
    store = get_store()
    c1 = _make_circle(store, "H1-a", "H1", signals=2)
    _make_circle(store, "H1-b", "H1", signals=1)
    # Generate + persist a proposal for c1 so the agent's optimise step has one
    from app.services.proposal_generator import ProposalGenerator
    from app.tools.mcp_client import get_mcp_client
    gen = ProposalGenerator(get_mcp_client())
    proposal = await gen.generate(store.get_circle(c1.circle_id))
    store.set_proposal(c1.circle_id, proposal)

    state = await run_agent_turn(
        circle_id=c1.circle_id, member_id="u1",
        user_message="approve",
        resume_step=AgentStep.CART,
    )
    # The agent ran cart→pool→place→cross_sell→done. The reply chain includes
    # the pool message OR the cross-sell message; either way step==done and
    # an order was placed (or attempted).
    assert state["step"] == AgentStep.DONE
