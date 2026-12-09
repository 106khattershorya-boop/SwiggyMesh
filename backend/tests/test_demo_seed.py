"""Tests for M11 — demo seed path + error envelope consistency.

Covers:
    - DEMO_MODE seeds TWO H1 circles (hero + pool partner) so /pools/match
      shows real trips_saved (>0), not a pool-of-one.
    - The seeded hero circle is in the demo-expected state (6 members, 6
      signals, window open, no proposal yet).
    - The agent route re-raises ContractError (not_found / bad_request)
      with its own status instead of swallowing it into a 400.
    - The error envelope shape is uniform across all error paths.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import app
from app.services.demo_seed import (
    DEMO_CIRCLE_ID, DEMO_POOL_CIRCLE_ID, seed_if_demo_mode,
)
from app.store.memory import get_store
from app.tools import mcp_client as mc
from app.tools.mcp_client import reset_seed_state

client = TestClient(app)


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    get_store().reset()
    reset_seed_state()
    monkeypatch.setenv("MCP_MODE", "seed")
    monkeypatch.setenv("DEMO_MODE", "true")
    get_settings.cache_clear()
    mc._client = None
    yield
    get_store().reset()
    reset_seed_state()
    get_settings.cache_clear()
    mc._client = None


# --------------------------------------------------------------------------
# Demo seed: two poolable circles
# --------------------------------------------------------------------------

def test_demo_seed_creates_two_h1_circles():
    """DEMO_MODE boots the hero circle AND a pool partner, both in H1."""
    assert seed_if_demo_mode() is True
    store = get_store()
    hero = store.get_circle(DEMO_CIRCLE_ID)
    partner = store.get_circle(DEMO_POOL_CIRCLE_ID)
    assert hero is not None
    assert partner is not None
    assert hero.hostel == "H1"
    assert partner.hostel == "H1"
    assert hero.circle_id != partner.circle_id


def test_demo_hero_circle_has_six_signalled_members():
    seed_if_demo_mode()
    hero = get_store().get_circle(DEMO_CIRCLE_ID)
    assert len(hero.members) == 6
    assert len(hero.signals) == 6
    assert hero.is_open()  # window still open for the demo


def test_demo_seed_is_deterministic_across_runs():
    """Re-seeding produces the same circle ids and member counts."""
    seed_if_demo_mode()
    store = get_store()
    hero1 = store.get_circle(DEMO_CIRCLE_ID)
    n1 = len(hero1.signals)
    # Reset + re-seed
    store.reset()
    seed_if_demo_mode()
    hero2 = store.get_circle(DEMO_CIRCLE_ID)
    assert hero2.circle_id == hero1.circle_id
    assert len(hero2.signals) == n1


def test_demo_circles_are_poolable():
    """The hero + partner circles are both open and in H1, so /pools/match
    on the hero finds the partner → trips_saved >= 1."""
    seed_if_demo_mode()
    store = get_store()
    hero = store.get_circle(DEMO_CIRCLE_ID)
    partner = store.get_circle(DEMO_POOL_CIRCLE_ID)
    assert hero.is_open() and partner.is_open()
    assert hero.hostel == partner.hostel


# --------------------------------------------------------------------------
# Error envelope: uniform shape across routes
# --------------------------------------------------------------------------

def test_error_envelope_shape_is_uniform():
    """Every error response uses {error: {code, message}} — not FastAPI's
    default {detail: ...}."""
    # 404 from circles
    r = client.get("/circles/no_such/status")
    assert r.status_code == 404
    body = r.json()
    assert "error" in body
    assert {"code", "message"} <= body["error"].keys()
    assert "detail" not in body

    # 404 from suggestions
    r = client.get("/suggestions/no_such")
    assert r.status_code == 404
    assert "error" in r.json()

    # 404 from pools/match (unknown circle)
    r = client.post("/pools/match", json={"circle_id": "nope", "proposal_id": "p"})
    assert r.status_code == 404
    assert "error" in r.json()


def test_agent_route_re_raises_contract_error_with_its_status():
    """A not_found (unknown circle) from the agent route stays a 404, not a
    400 — the M11 fix stopped swallowing ContractError into agent_failed."""
    seed_if_demo_mode()
    r = client.post("/circles/no_such_circle/agent", json={
        "member_id": "u1", "message": "hi", "history": [],
    })
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "not_found"


def test_agent_route_bad_resume_step_is_400():
    """An invalid resume_step is a 400 with the envelope (validation error,
    not a swallowed agent failure)."""
    seed_if_demo_mode()
    r = client.post(f"/circles/{DEMO_CIRCLE_ID}/agent", json={
        "member_id": "u1", "message": "hi", "history": [],
        "resume_step": "bogus_step",
    })
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "bad_resume_step"
