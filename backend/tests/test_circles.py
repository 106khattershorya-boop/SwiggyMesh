"""Tests for M4 — in-memory store + real circle endpoints.

Covers the create→signal→status flow that the demo video walks, plus the
edge cases a real user would hit: unknown circle, window closure, idempotent
re-signaling, and DEMO_MODE seeding.
"""
from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.store.memory import get_store
from app.services import demo_seed


@pytest.fixture(autouse=True)
def _isolated_store():
    """Each test starts with a clean store. DEMO_MODE is off by default."""
    get_store().reset()
    yield
    get_store().reset()


@pytest.fixture
def client():
    """TestClient with DEMO_MODE off (the default .env)."""
    return TestClient(app)


@pytest.fixture
def demo_client(monkeypatch):
    """TestClient with DEMO_MODE on — re-seeds via the lifespan."""
    # Flip the cached settings so demo_mode is true, then re-trigger the seed.
    from app.config import get_settings
    get_settings.cache_clear()
    monkeypatch.setenv("DEMO_MODE", "true")
    demo_seed.seed_if_demo_mode()
    return TestClient(app)


# --------------------------------------------------------------------------
# create → signal → status happy path
# --------------------------------------------------------------------------

def test_create_circle_returns_201_with_id(client):
    resp = client.post("/circles", json={"name": "H1 Late Night", "hostel": "H1"})
    assert resp.status_code == 201
    body = resp.json()
    assert body["circle_id"].startswith("c_")
    assert body["name"] == "H1 Late Night"
    assert body["hostel"] == "H1"
    assert body["window_minutes"] == 15
    assert body["members"] == []


def test_signal_then_status_shows_the_signal(client):
    # create
    c = client.post("/circles", json={"name": "H1", "hostel": "H1"}).json()
    cid = c["circle_id"]
    # signal
    sig = client.post(f"/circles/{cid}/signal", json={
        "member_id": "u1", "budget": 180, "diet": "veg",
        "time_limit_min": 40, "craving": "something cheesy",
    })
    assert sig.status_code == 200
    assert sig.json()["member_id"] == "u1"
    assert sig.json()["budget"] == 180
    # status reflects it
    st = client.get(f"/circles/{cid}/status")
    assert st.status_code == 200
    body = st.json()
    assert body["is_open"] is True
    assert len(body["signals"]) == 1
    assert body["signals"][0]["member_id"] == "u1"
    assert body["window_closes_at"] is not None  # opened on first signal


def test_multiple_members_signal_and_show_in_status(client):
    c = client.post("/circles", json={"name": "H1", "hostel": "H1"}).json()
    cid = c["circle_id"]
    for mid in ["u1", "u2", "u3"]:
        client.post(f"/circles/{cid}/signal", json={
            "member_id": mid, "budget": 150, "diet": "veg", "time_limit_min": 30,
        })
    st = client.get(f"/circles/{cid}/status").json()
    assert len(st["signals"]) == 3
    assert len(st["members"]) == 3  # auto-registered on signal


def test_re_signal_updates_existing_member(client):
    """Signaling again with a new budget replaces the old signal (idempotent)."""
    c = client.post("/circles", json={"name": "H1", "hostel": "H1"}).json()
    cid = c["circle_id"]
    client.post(f"/circles/{cid}/signal", json={
        "member_id": "u1", "budget": 100, "diet": "veg", "time_limit_min": 30,
    })
    client.post(f"/circles/{cid}/signal", json={
        "member_id": "u1", "budget": 200, "diet": "veg", "time_limit_min": 30,
    })
    st = client.get(f"/circles/{cid}/status").json()
    assert len(st["signals"]) == 1  # not 2 — updated, not appended
    assert st["signals"][0]["budget"] == 200


# --------------------------------------------------------------------------
# Error cases — uniform ErrorBody envelope
# --------------------------------------------------------------------------

def test_signal_unknown_circle_returns_404_envelope(client):
    resp = client.post("/circles/nope/signal", json={
        "member_id": "u1", "budget": 100, "diet": "veg", "time_limit_min": 30,
    })
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "not_found"
    assert "circle" in resp.json()["error"]["message"]


def test_status_unknown_circle_returns_404_envelope(client):
    resp = client.get("/circles/nope/status")
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "not_found"


def test_signal_after_window_closed_returns_400(client):
    """A 1-minute window closes almost immediately; second signal is rejected."""
    c = client.post("/circles", json={
        "name": "H1", "hostel": "H1", "window_minutes": 1,
    }).json()
    cid = c["circle_id"]
    # first signal opens a 1-min window
    client.post(f"/circles/{cid}/signal", json={
        "member_id": "u1", "budget": 100, "diet": "veg", "time_limit_min": 30,
    })
    # force the window closed by backdating window_closes_at in the store
    from datetime import datetime, timedelta, timezone
    rec = get_store().get_circle(cid)
    rec.window_closes_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    # second signal should be rejected
    resp = client.post(f"/circles/{cid}/signal", json={
        "member_id": "u2", "budget": 100, "diet": "veg", "time_limit_min": 30,
    })
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "window_closed"


# --------------------------------------------------------------------------
# DEMO_MODE seeding
# --------------------------------------------------------------------------

def test_demo_mode_seeds_hero_circle():
    """seed_if_demo_mode drops in the hero circle with 6 members + 6 signals."""
    get_store().reset()
    # DEMO_MODE is off by default → no seed
    assert demo_seed.seed_if_demo_mode() is False
    # flip it on via env, clear cache, seed
    os.environ["DEMO_MODE"] = "true"
    from app.config import get_settings
    get_settings.cache_clear()
    try:
        assert demo_seed.seed_if_demo_mode() is True
        rec = get_store().get_circle(demo_seed.DEMO_CIRCLE_ID)
        assert rec is not None
        assert rec.name == "Hostel H1 · Late Night"
        assert len(rec.members) == 6
        assert len(rec.signals) == 6
        # budgets match the worked example
        budgets = {s.member_id: s.budget for s in rec.signals}
        assert budgets == {"u1": 180, "u2": 150, "u3": 120, "u4": 200, "u5": 100, "u6": 160}
    finally:
        os.environ.pop("DEMO_MODE", None)
        get_settings.cache_clear()


def test_demo_circle_visible_via_status(demo_client):
    """The seeded hero circle is queryable through GET /status."""
    resp = demo_client.get(f"/circles/{demo_seed.DEMO_CIRCLE_ID}/status")
    assert resp.status_code == 200
    body = resp.json()
    assert body["name"] == "Hostel H1 · Late Night"
    assert len(body["signals"]) == 6
    assert {m["member_id"] for m in body["members"]} == {
        "u1", "u2", "u3", "u4", "u5", "u6",
    }


# --------------------------------------------------------------------------
# Store unit tests (no HTTP)
# --------------------------------------------------------------------------

def test_store_create_then_get_roundtrips():
    from app.models.schemas import CircleCreate
    store = get_store()
    rec = store.create_circle(CircleCreate(name="H1", hostel="H1"))
    again = store.get_circle(rec.circle_id)
    assert again is rec  # same object — in-memory store
    assert store.get_circle("nope") is None


def test_store_is_thread_safe():
    """100 concurrent signals from 100 threads must not lose any."""
    import threading
    from app.models.schemas import CircleCreate, SignalAck, Diet
    from datetime import datetime, timezone
    store = get_store()
    rec = store.create_circle(CircleCreate(name="H1", hostel="H1", window_minutes=60))

    def signal(i):
        store.add_signal(rec.circle_id, SignalAck(
            circle_id=rec.circle_id, member_id=f"u{i}", budget=100,
            diet=Diet.VEG, time_limit_min=30,
            signal_at=datetime.now(timezone.utc),
        ))

    threads = [threading.Thread(target=signal, args=(i,)) for i in range(100)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(store.get_circle(rec.circle_id).signals) == 100
