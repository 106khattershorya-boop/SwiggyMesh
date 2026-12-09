"""Tests for M7 — the LangGraph agent.

All tests run with ``LLM_MODE=stub`` so the suite is deterministic and
offline (no z-ai CLI calls). The stub LLM returns canned replies keyed off
the system prompt, so the full graph topology — intake → retrieve →
optimise → cart → pool → place → cross-sell → done — is exercised without
a live model.

The deterministic core (proposal_generator, mcp_client, orders) is the
same code the live agent uses, so stub-mode tests validate the real
journey logic; only the *phrasing* of replies differs.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.agent import run_agent_turn
from app.agent.state import AgentStep
from app.config import get_settings
from app.main import app
from app.models.schemas import CircleCreate, Diet, MemberRef, SignalAck
from app.store.memory import MemoryStore, get_store
from app.tools.llm_client import reset_llm_client
from app.tools.mcp_client import reset_seed_state
from datetime import datetime, timezone


# --------------------------------------------------------------------------
# Fixtures
# --------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    """Each test gets a clean store + seed MCP state + stub LLM."""
    get_store().reset()
    reset_seed_state()
    reset_llm_client()
    monkeypatch.setenv("LLM_MODE", "stub")
    monkeypatch.setenv("MCP_MODE", "seed")
    get_settings.cache_clear()
    import app.tools.mcp_client as mc
    mc._client = None
    yield
    get_store().reset()
    reset_seed_state()
    reset_llm_client()
    get_settings.cache_clear()
    mc._client = None


@pytest.fixture
def http():
    return TestClient(app)


def _seed_circle_with_signals(store: MemoryStore, n: int = 3):
    """Create a circle with n signalled members (veg, ₹200, 45min, paratha)."""
    rec = store.create_circle(CircleCreate(name="Test", hostel="H1"))
    for i in range(1, n + 1):
        store.add_member(rec.circle_id, MemberRef(member_id=f"u{i}", name=f"M{i}"))
        store.add_signal(rec.circle_id, SignalAck(
            circle_id=rec.circle_id, member_id=f"u{i}", budget=200,
            diet=Diet.VEG, time_limit_min=45, craving="paratha",
            signal_at=datetime.now(timezone.utc),
        ))
    return rec


# --------------------------------------------------------------------------
# AgentStep enum
# --------------------------------------------------------------------------

def test_agent_step_values():
    """The seven journey steps exist in order."""
    steps = [s.value for s in AgentStep]
    assert steps == [
        "intake", "retrieve", "optimise", "cart",
        "pool", "place", "cross_sell", "done",
    ]


# --------------------------------------------------------------------------
# Intake node — extraction + clarification
# --------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_intake_extracts_prefs_and_advances():
    """A message with full prefs → intake extracts, commits signal, → retrieve."""
    store = get_store()
    rec = _seed_circle_with_signals(store, n=0)  # empty circle, no signals yet
    # The stub LLM returns {diet:veg, budget:200, time_limit_min:45, confidence:high}
    state = await run_agent_turn(
        circle_id=rec.circle_id, member_id="u1",
        user_message="veg, budget 200, 45 min",
    )
    # In stub mode the intake extracts high-confidence prefs, commits the
    # signal, and advances. With 1 signal the optimise step runs and may
    # produce a proposal or no_fit depending on the candidate restaurants.
    assert state["step"] in (AgentStep.CART, AgentStep.DONE)
    # The signal was committed to the store
    circle = store.get_circle(rec.circle_id)
    assert any(s.member_id == "u1" for s in circle.signals)


@pytest.mark.asyncio
async def test_intake_asks_clarifying_question_when_prefs_missing():
    """A vague message → intake sets a pending_question and stops."""
    store = get_store()
    rec = _seed_circle_with_signals(store, n=0)
    # Override the stub to return low-confidence (missing fields). We do this
    # by sending a message the heuristic fallback can't parse either.
    import app.tools.llm_client as lc
    # Force the stub to return a low-confidence extraction
    original = lc.LLMClient._stub_reply
    def low_stub(self, prompt, system):
        import json
        return lc.LLMResponse(
            content=json.dumps({"confidence": "low"}),
            model="stub", raw={"stub": True},
        )
    lc.LLMClient._stub_reply = low_stub
    try:
        state = await run_agent_turn(
            circle_id=rec.circle_id, member_id="u1",
            user_message="hey",
        )
    finally:
        lc.LLMClient._stub_reply = original
    assert state["step"] == AgentStep.INTAKE
    assert state["pending_question"] is not None
    assert "diet" in state["pending_question"].lower() or "budget" in state["pending_question"].lower()


# --------------------------------------------------------------------------
# Full journey — intake → ... → done with an order_id
# --------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_full_journey_places_order():
    """Pre-seed 3 signals, then run the agent → should reach 'done' with an
    order_id (the full journey: optimise → cart → place → cross_sell)."""
    store = get_store()
    rec = _seed_circle_with_signals(store, n=3)
    # u1 talks to the agent. With 3 signals already in the store, intake
    # extracts u1's prefs (stub → high confidence), commits u1's signal
    # (now 4 signals), and the graph runs through to cart.
    state = await run_agent_turn(
        circle_id=rec.circle_id, member_id="u1",
        user_message="veg, budget 200, 45 min, craving paratha",
    )
    # Should have produced a proposal and stopped at cart (pending approval).
    assert state["step"] == AgentStep.CART
    assert state["proposal"] is not None
    assert state["proposal"].status.value == "pending"
    assert state["pending_question"] is not None  # the presentation

    # Turn 2: resume at cart with "approve" → places the order → cross_sell → done
    state2 = await run_agent_turn(
        circle_id=rec.circle_id, member_id="u1",
        user_message="approve",
        resume_step=AgentStep.CART,
    )
    assert state2["step"] == AgentStep.DONE
    assert state2["order_id"] is not None
    assert state2["order_id"].startswith("ord_")
    assert state2["error"] is None


# --------------------------------------------------------------------------
# No-fit handling
# --------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_no_fit_when_budget_impossible():
    """A member whose budget excludes every restaurant → no_fit, step=done."""
    store = get_store()
    rec = _seed_circle_with_signals(store, n=0)
    # Override stub to extract an impossible budget (₹1)
    import app.tools.llm_client as lc
    import json
    original = lc.LLMClient._stub_reply
    def broke_stub(self, prompt, system):
        return lc.LLMResponse(
            content=json.dumps({
                "diet": "veg", "budget": 1, "time_limit_min": 45,
                "craving": None, "confidence": "high",
            }),
            model="stub", raw={"stub": True},
        )
    lc.LLMClient._stub_reply = broke_stub
    try:
        state = await run_agent_turn(
            circle_id=rec.circle_id, member_id="u1",
            user_message="budget 1 rupee",
        )
    finally:
        lc.LLMClient._stub_reply = original
    # intake commits the ₹1 signal, optimise runs, returns no_fit
    assert state["step"] == AgentStep.DONE
    assert state["proposal"] is not None
    assert state["proposal"].status.value == "no_fit"


# --------------------------------------------------------------------------
# Resume logic
# --------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_resume_at_cart_reloads_proposal():
    """Resuming at cart reloads the persisted proposal from the store."""
    store = get_store()
    rec = _seed_circle_with_signals(store, n=3)
    # First, generate a proposal via the /propose route so it's persisted
    from app.services.proposal_generator import ProposalGenerator
    from app.tools.mcp_client import get_mcp_client
    gen = ProposalGenerator(get_mcp_client())
    proposal = await gen.generate(store.get_circle(rec.circle_id))
    store.set_proposal(rec.circle_id, proposal)

    # Now resume the agent at cart with "approve" — it should find the proposal
    state = await run_agent_turn(
        circle_id=rec.circle_id, member_id="u1",
        user_message="approve",
        resume_step=AgentStep.CART,
    )
    assert state["step"] == AgentStep.DONE
    assert state["order_id"] is not None


@pytest.mark.asyncio
async def test_resume_at_cart_with_edit_stays_in_cart():
    """Resuming at cart with an edit request → stays in cart, asks what to change."""
    store = get_store()
    rec = _seed_circle_with_signals(store, n=3)
    from app.services.proposal_generator import ProposalGenerator
    from app.tools.mcp_client import get_mcp_client
    gen = ProposalGenerator(get_mcp_client())
    proposal = await gen.generate(store.get_circle(rec.circle_id))
    store.set_proposal(rec.circle_id, proposal)

    state = await run_agent_turn(
        circle_id=rec.circle_id, member_id="u1",
        user_message="edit",
        resume_step=AgentStep.CART,
    )
    assert state["step"] == AgentStep.CART
    assert state["pending_question"] is not None
    assert "change" in state["pending_question"].lower()


# --------------------------------------------------------------------------
# HTTP route
# --------------------------------------------------------------------------

def test_http_agent_unknown_circle_404(http):
    resp = http.post("/circles/nope/agent", json={
        "member_id": "u1", "message": "hi", "history": [],
    })
    assert resp.status_code == 404


def test_http_agent_empty_message_400(http):
    c = http.post("/circles", json={"name": "T", "hostel": "H1"}).json()
    resp = http.post(f"/circles/{c['circle_id']}/agent", json={
        "member_id": "u1", "message": "", "history": [],
    })
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "empty_message"


def test_http_agent_turn_returns_reply_and_step(http):
    """One agent turn via HTTP returns the reply, step, and history."""
    c = http.post("/circles", json={"name": "T", "hostel": "H1"}).json()
    cid = c["circle_id"]
    # Seed 2 other members so optimise has a group
    for i in (2, 3):
        http.post(f"/circles/{cid}/signal", json={
            "member_id": f"u{i}", "budget": 200, "diet": "veg",
            "time_limit_min": 45, "craving": "paratha",
        })
    resp = http.post(f"/circles/{cid}/agent", json={
        "member_id": "u1",
        "message": "veg, budget 200, 45 min, craving paratha",
        "history": [],
    })
    assert resp.status_code == 200, resp.text
    d = resp.json()
    assert d["circle_id"] == cid
    assert d["member_id"] == "u1"
    assert d["reply"]  # non-empty
    assert d["step"] in ("cart", "done", "intake")
    # History includes the user turn + assistant reply
    assert len(d["history"]) >= 2
    assert d["history"][-1]["role"] == "assistant"


def test_http_agent_resume_places_order(http):
    """The full two-turn flow over HTTP: turn 1 → cart, turn 2 (resume) → done."""
    c = http.post("/circles", json={"name": "T", "hostel": "H1"}).json()
    cid = c["circle_id"]
    for i in (2, 3):
        http.post(f"/circles/{cid}/signal", json={
            "member_id": f"u{i}", "budget": 200, "diet": "veg",
            "time_limit_min": 45, "craving": "paratha",
        })
    # Turn 1
    r1 = http.post(f"/circles/{cid}/agent", json={
        "member_id": "u1",
        "message": "veg, budget 200, 45 min, craving paratha",
        "history": [],
    }).json()
    assert r1["step"] == "cart"
    assert r1["proposal"]["status"] == "pending"
    history = r1["history"]
    # Turn 2: resume at cart with approve
    r2 = http.post(f"/circles/{cid}/agent", json={
        "member_id": "u1",
        "message": "approve",
        "resume_step": "cart",
        "history": history,
    }).json()
    assert r2["step"] == "done"
    assert r2["order_id"] is not None
    assert r2["order_id"].startswith("ord_")


def test_http_agent_bad_resume_step_400(http):
    c = http.post("/circles", json={"name": "T", "hostel": "H1"}).json()
    resp = http.post(f"/circles/{c['circle_id']}/agent", json={
        "member_id": "u1", "message": "hi",
        "resume_step": "bogus", "history": [],
    })
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "bad_resume_step"
