"""Regression tests for the handover work: dev reset, pooled cart, tracking
progression, solver variety, stable suggestions and three-sided economics."""
from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import app
from app.services import economics as econ_mod
from app.services.demo_seed import DEMO_CIRCLE_ID, DEMO_POOL_CIRCLE_ID, seed_demo_state
from app.services.suggestions import SuggestionGenerator
from app.store.memory import get_store
from app.tools import llm_client as lc
from app.tools.mcp_client import _SEED_ORDERS, reset_seed_state


@pytest.fixture()
def client():
    get_store().reset()
    reset_seed_state()
    lc._client = lc.LLMClient(mode="stub")
    seed_demo_state()
    yield TestClient(app)
    get_store().reset()
    reset_seed_state()
    lc.reset_llm_client()


def _journey(c):
    prop = c.post(f"/circles/{DEMO_CIRCLE_ID}/propose").json()
    for mid in ("u1", "u2", "u3", "u4", "u5", "u6"):
        c.post(f"/proposals/{prop['proposal_id']}/approve", json={"member_id": mid, "approved": True})
    pool = c.post("/pools/match", json={"circle_id": DEMO_CIRCLE_ID, "proposal_id": prop["proposal_id"]}).json()
    return prop, pool


# ---- /dev/reset ------------------------------------------------------------

def test_dev_reset_clears_state_and_reseeds(client, monkeypatch):
    monkeypatch.setenv("ENABLE_DEV_ROUTES", "true")
    get_settings.cache_clear()
    try:
        _journey(client)
        assert get_store().get_proposal(DEMO_CIRCLE_ID) is not None
        r = client.post("/dev/reset")
        assert r.status_code == 200
        assert r.json()["seeded_circles"] == [DEMO_CIRCLE_ID, DEMO_POOL_CIRCLE_ID]
        assert get_store().get_proposal(DEMO_CIRCLE_ID) is None  # hero wiped, reseeded fresh
        assert get_store().get_proposal(DEMO_POOL_CIRCLE_ID) is not None  # partner cart restored
        assert client.get(f"/circles/{DEMO_CIRCLE_ID}/status").status_code == 200
    finally:
        monkeypatch.setenv("ENABLE_DEV_ROUTES", "false")
        get_settings.cache_clear()


def test_dev_reset_is_404_when_disabled(client, monkeypatch):
    monkeypatch.setenv("ENABLE_DEV_ROUTES", "false")
    monkeypatch.setenv("DEMO_MODE", "false")
    get_settings.cache_clear()
    assert client.post("/dev/reset").status_code == 404


def test_dev_reset_without_reseed(client, monkeypatch):
    monkeypatch.setenv("ENABLE_DEV_ROUTES", "true")
    get_settings.cache_clear()
    try:
        r = client.post("/dev/reset?reseed=false")
        assert r.json()["seeded_circles"] == []
        assert client.get(f"/circles/{DEMO_CIRCLE_ID}/status").status_code == 404
    finally:
        monkeypatch.setenv("ENABLE_DEV_ROUTES", "false")
        get_settings.cache_clear()


# ---- solver ----------------------------------------------------------------

def test_hero_proposal_is_per_member_and_diet_correct(client):
    prop, _ = _journey(client)
    assert prop["status"] == "pending"
    assert len(prop["items"]) >= 3, "mixed diets should yield several different dishes"
    signals = {s["member_id"]: s for s in client.get(f"/circles/{DEMO_CIRCLE_ID}/status").json()["signals"]}
    assigned = {mid: it for it in prop["items"] for mid in it["assigned_to"]}
    shares = {sh["member_id"]: sh["share"] for sh in prop["share_per_member"]}
    for mid, sig in signals.items():
        if sig["diet"] == "non_veg":
            assert assigned[mid]["diet"] == "non_veg"
        if sig["diet"] in ("veg", "jain"):
            assert assigned[mid]["diet"] in ("veg", "jain")
        assert shares[mid] <= sig["budget"]
    assert sum(shares.values()) == prop["total"]


# ---- pool + order ----------------------------------------------------------

def test_pool_counts_all_students_and_includes_partner_cart(client):
    prop, pool = _journey(client)
    assert pool["member_count"] == 9
    assert pool["trips_saved"] == 8
    assert pool["total"] == prop["total"] + 330


def test_placing_a_pool_builds_one_merged_cart(client):
    _, pool = _journey(client)
    placed = client.post(f"/orders/{pool['pool_id']}/place")
    assert placed.status_code == 201, placed.text
    rec = _SEED_ORDERS[placed.json()["order_id"]]
    # hero 650 + partner 330 at the same restaurant → one ₹980 food cart
    assert rec["to_pay"] >= 980


def test_tracking_advances_through_five_stages_with_gate_and_rider(client, monkeypatch):
    monkeypatch.setenv("SEED_TRACK_STEP_SECONDS", "0.1")
    get_settings.cache_clear()
    try:
        _, pool = _journey(client)
        oid = client.post(f"/orders/{pool['pool_id']}/place").json()["order_id"]
        first = client.get(f"/orders/{oid}/track").json()
        assert first["current_stage"] == "placed"
        assert first["gate_point"] == "H1 Gate A"
        time.sleep(0.65)
        last = client.get(f"/orders/{oid}/track").json()
        assert last["current_stage"] == "delivered_at_gate"
        assert [e["stage"] for e in last["events"]] == [
            "placed", "accepted", "preparing", "picked_up", "delivered_at_gate",
        ]
        etas = [e["eta_min"] for e in last["events"]]
        assert etas == sorted(etas, reverse=True), "ETA must count down over time"
        assert last["rider_label"].startswith("Rider RA-")
        assert last["mode"] == "simulated"
    finally:
        monkeypatch.setenv("SEED_TRACK_STEP_SECONDS", "8")
        get_settings.cache_clear()


# ---- suggestions -----------------------------------------------------------

def test_suggestions_are_stable_across_calls(client):
    gen = SuggestionGenerator(get_store())
    a = gen.generate(DEMO_CIRCLE_ID).model_dump()
    b = gen.generate(DEMO_CIRCLE_ID).model_dump()
    assert a == b
    # crc32-based, so the pick for a known id never changes between processes
    from datetime import datetime, timezone
    fixed = datetime(2026, 12, 11, 22, 5, tzinfo=timezone.utc)
    cards = gen.generate(DEMO_CIRCLE_ID, now=fixed).cards
    assert [c.kind for c in cards] == ["instamart", "dineout"]


# ---- economics -------------------------------------------------------------

def test_economics_three_sided_numbers(client):
    _journey(client)
    e = client.get(f"/circles/{DEMO_CIRCLE_ID}/economics").json()
    assert e["member_count"] == 9 and e["trips_saved"] == 8
    n = e["member_count"]
    # rider: one pooled trip + batch bonus for the 8 extra orders
    assert e["rider_batch_bonus"] == (n - 1) * econ_mod.RIDER_BATCH_BONUS_PER_EXTRA
    assert e["rider_pooled_earnings"] == econ_mod.RIDER_PAY_PER_TRIP + e["rider_batch_bonus"]
    assert e["rider_pooled_hourly"] > e["rider_solo_hourly"]
    # student: discount is a % of food, on top of the delivery-fee saving
    assert e["student_discount_total"] == round(e["food_total"] * econ_mod.STUDENT_DISCOUNT_PCT)
    assert e["total_saving_per_head"] == e["saving_per_head"] + e["student_discount_per_head"]
    # swiggy: delta is exactly pooled − solo, and the waterfall carries it
    assert e["swiggy_margin_delta"] == e["swiggy_pooled_net_margin"] - e["swiggy_solo_net_margin"]
    line = next(x for x in e["waterfall"] if x["party"] == "swiggy")
    assert line["amount"] == e["swiggy_margin_delta"]
    assert e["inputs_are_assumed"] is True and "commission_pct" in e["assumptions"]


def test_economics_single_member_has_no_discount_or_bonus():
    get_store().reset()
    from app.models.schemas import CircleCreate
    rec = get_store().create_circle(CircleCreate(name="Solo", hostel="H1"))
    e = econ_mod.EconomicsCalculator(get_store()).calculate(rec.circle_id)
    assert e.student_discount_total == 0 and e.rider_batch_bonus == 0
    assert e.swiggy_margin_delta == e.swiggy_pooled_net_margin - e.swiggy_solo_net_margin
    get_store().reset()


# ---- root reports the LLM state --------------------------------------------

def test_root_reports_llm_state(client):
    body = client.get("/").json()
    assert body["llm"]["effective"] in ("stub", "live")
    assert {"mode_setting", "provider", "model"} <= set(body["llm"])
