"""Agent parsing, proposal alternatives, no-fit explanation, live-order guard, LAN CORS."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.agent.parse import parse_preferences, sane
from app.config import get_settings
from app.main import app
from app.services.demo_seed import DEMO_CIRCLE_ID, seed_demo_state
from app.store.memory import get_store
from app.tools import llm_client as lc
from app.tools.mcp_client import reset_seed_state

REF = datetime(2026, 12, 11, 22, 5, tzinfo=timezone.utc)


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


# ---- parsing -------------------------------------------------------------

@pytest.mark.parametrize("text,expected", [
    ("veg, under 150, food by 10:45", {"diet": "veg", "budget": 150, "time_limit_min": 40}),
    ("30 mins, veg, under 150, food by 10:45", {"diet": "veg", "budget": 150, "time_limit_min": 30}),
    ("non veg ₹200 within 40 min craving biryani",
     {"diet": "non_veg", "budget": 200, "time_limit_min": 40, "craving": "biryani"}),
    ("jain 100 rs by 11 pm", {"diet": "jain", "budget": 100, "time_limit_min": 55}),
    ("under 120", {"budget": 120}),
])
def test_parse_preferences(text, expected):
    assert parse_preferences([text], REF) == expected


def test_explicit_minutes_beat_clock_time_and_later_messages_win():
    assert parse_preferences(["veg under 100 in 20 min", "make it 45 min"], REF)["time_limit_min"] == 45


def test_sane_drops_implausible_llm_numbers():
    assert sane({"budget": 150, "time_limit_min": 3}) == {"budget": 150}
    assert sane({"budget": "lots"}) == {}


def test_agent_does_not_depend_on_llm_numbers(client):
    """Repro of the screenshot bug: the model misreads time; the rules win."""
    original = lc.LLMClient.chat_json
    lc.LLMClient.chat_json = lambda self, prompt, system=None: {"diet": "veg", "budget": 30, "time_limit_min": 10}
    try:
        r = client.post(f"/circles/{DEMO_CIRCLE_ID}/agent", json={
            "member_id": "u1", "message": "30 mins, veg, under 150, food by 10:45", "history": []}).json()
    finally:
        lc.LLMClient.chat_json = original
    assert r["step"] != "intake", r["reply"]
    sig = next(s for s in client.get(f"/circles/{DEMO_CIRCLE_ID}/status").json()["signals"] if s["member_id"] == "u1")
    assert (sig["budget"], sig["time_limit_min"], sig["diet"]) == (150, 30, "veg")


def test_agent_asks_only_for_what_is_missing(client, monkeypatch):
    monkeypatch.setattr(lc.LLMClient, "chat_json", lambda self, prompt, system=None: {})
    r = client.post(f"/circles/{DEMO_CIRCLE_ID}/agent", json={
        "member_id": "u9", "message": "veg please", "history": []}).json()
    assert r["step"] == "intake"
    assert "budget" in r["reply"] and "time limit" in r["reply"] and "diet" not in r["reply"].split("still need")[1]


def test_agent_reply_keeps_ack_and_explains_no_fit(client):
    r = client.post(f"/circles/{DEMO_CIRCLE_ID}/agent", json={
        "member_id": "u1", "message": "veg, under 40, within 30 min", "history": []}).json()
    assert "Got it" in r["reply"] and "couldn't find" in r["reply"]
    assert "Closest was" in r["reply"]


# ---- proposal alternatives -----------------------------------------------

def test_alternative_carries_an_id_and_switching_works(client):
    first = client.post(f"/circles/{DEMO_CIRCLE_ID}/propose").json()
    alt = first["alternative"]
    assert alt["restaurant_id"] and alt["restaurant"] != first["restaurant"]
    switched = client.post(f"/circles/{DEMO_CIRCLE_ID}/propose", json={"restaurant_id": alt["restaurant_id"]}).json()
    assert switched["status"] == "pending"
    assert switched["restaurant_id"] == alt["restaurant_id"]
    assert switched["alternative"]["restaurant_id"] == first["restaurant_id"]  # and back again
    # the switched proposal is the stored one (approve/pool act on it)
    assert get_store().get_proposal(DEMO_CIRCLE_ID).proposal_id == switched["proposal_id"]


def test_another_proposal_excludes_seen_restaurants(client):
    first = client.post(f"/circles/{DEMO_CIRCLE_ID}/propose").json()
    second = client.post(f"/circles/{DEMO_CIRCLE_ID}/propose", json={"exclude": [first["restaurant_id"]]}).json()
    assert second["status"] == "pending" and second["restaurant_id"] != first["restaurant_id"]
    seen = [first["restaurant_id"], second["restaurant_id"]]
    third = client.post(f"/circles/{DEMO_CIRCLE_ID}/propose", json={"exclude": seen}).json()
    while third["status"] == "pending":  # keep excluding until the options run out
        seen.append(third["restaurant_id"])
        third = client.post(f"/circles/{DEMO_CIRCLE_ID}/propose", json={"exclude": seen}).json()
    assert third["status"] == "no_fit" and "all the restaurants" in third["why_fits"][0]["reason"]


def test_switching_to_a_restaurant_that_does_not_fit_is_a_no_fit(client):
    p = client.post(f"/circles/{DEMO_CIRCLE_ID}/propose", json={"restaurant_id": "r3"}).json()
    assert p["status"] == "no_fit"


def test_propose_without_body_still_works(client):
    assert client.post(f"/circles/{DEMO_CIRCLE_ID}/propose").status_code == 200


# ---- live order guard -----------------------------------------------------

def test_live_orders_are_refused_unless_explicitly_allowed(client, monkeypatch):
    from app.tools.mcp_client import SwiggyMCPClient
    prop = client.post(f"/circles/{DEMO_CIRCLE_ID}/propose").json()
    monkeypatch.setattr(SwiggyMCPClient, "is_live", property(lambda self: True))
    monkeypatch.setenv("SWIGGY_ALLOW_LIVE_ORDERS", "false")
    get_settings.cache_clear()
    r = client.post(f"/orders/{DEMO_CIRCLE_ID}/place")
    assert r.status_code == 400 and r.json()["error"]["code"] == "live_orders_disabled"


# ---- LAN CORS --------------------------------------------------------------

def test_lan_origin_allowed_but_random_origin_not(client):
    ok = client.options("/circles/x/propose", headers={"Origin": "http://192.168.1.23:5173", "Access-Control-Request-Method": "POST"})
    assert ok.headers.get("access-control-allow-origin") == "http://192.168.1.23:5173"
    bad = client.options("/circles/x/propose", headers={"Origin": "http://evil.example.com", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in bad.headers
