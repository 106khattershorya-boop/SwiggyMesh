"""Tests for M3 — mock responses + seed data.

These prove three things Dev B's whole week depends on:
1. The mock generator builds every mock from a real model instance (contract-valid).
2. Every committed mock JSON re-validates against its schema (no drift).
3. GET /mocks/{name} serves them, and the maths in the worked example is right.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models import schemas as s
from app.tools import seed_mocks

client = TestClient(app)

CONTRACT_MOCKS = Path(__file__).resolve().parents[2] / "contract" / "mocks"
SEED_DIR = Path(__file__).resolve().parents[1] / "data" / "seed"


# --------------------------------------------------------------------------
# The generator builds every mock from a real model instance
# --------------------------------------------------------------------------

def test_generator_builds_all_fourteen_mocks():
    built = seed_mocks.build_all()
    expected = {
        "circles_create", "circles_signal", "circles_status",
        "proposals_propose", "proposals_approve",
        "pools_match", "orders_place", "orders_track", "suggestions",
        "circle_economics", "agent_turn", "proposals_propose_alt",
        "menu_r6", "menu_r9",
    }
    assert set(built.keys()) == expected


def test_generator_writes_json_files(tmp_path):
    rc = seed_mocks.write_all(tmp_path)
    assert rc == 0
    written = {p.stem for p in tmp_path.glob("*.json")}
    assert len(written) == 14


# --------------------------------------------------------------------------
# Every committed mock re-validates against its schema (no drift)
# --------------------------------------------------------------------------

# mock name → (response model, top-level key if wrapped, or None)
MOCK_MODEL_MAP = {
    "circles_create":    s.Circle,
    "circles_signal":    s.SignalAck,
    "circles_status":    s.CircleStatus,
    "proposals_propose": s.Proposal,
    "proposals_approve": s.ApproveAck,
    "pools_match":       s.Pool,
    "orders_place":      s.PlaceAck,
    "orders_track":      s.TrackTimeline,
    "suggestions":       s.Suggestions,
    "circle_economics":  s.PoolEconomics,
    "agent_turn":        s.AgentTurnOut,
    "proposals_propose_alt": s.Proposal,
    "menu_r6": s.RestaurantMenuOut,
    "menu_r9": s.RestaurantMenuOut,
}


@pytest.mark.parametrize("name,model", list(MOCK_MODEL_MAP.items()))
def test_committed_mock_validates_against_schema(name, model):
    """If this fails, run `python -m app.tools.seed_mocks` to regenerate."""
    path = CONTRACT_MOCKS / f"{name}.json"
    assert path.exists(), f"missing {path} — run the generator"
    payload = json.loads(path.read_text(encoding="utf-8"))
    # model_validate raises if the committed JSON has drifted from the schema
    instance = model.model_validate(payload)
    assert instance is not None


# --------------------------------------------------------------------------
# The worked-example maths in the proposal mock is correct
# --------------------------------------------------------------------------

def test_proposal_mock_total_matches_item_sum():
    path = CONTRACT_MOCKS / "proposals_propose.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    item_total = sum(i["price"] * i["quantity"] for i in payload["items"])
    assert payload["total"] == item_total, (
        f"total {payload['total']} != sum of items {item_total}"
    )


def test_proposal_mock_shares_sum_to_total():
    path = CONTRACT_MOCKS / "proposals_propose.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    share_sum = sum(sh["share"] for sh in payload["share_per_member"])
    assert share_sum == payload["total"], (
        f"sum of shares {share_sum} != total {payload['total']}"
    )


def test_pool_mock_trips_saved_is_member_count_minus_one():
    """9 students (hero circle + Floor-2 partner) pooled into 1 trip = 8 saved."""
    path = CONTRACT_MOCKS / "pools_match.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["member_count"] == 9
    assert payload["trips_saved"] == 8
    assert len(payload["rooms"]) == 9


def test_orders_place_mock_is_simulated():
    """Prototype honesty: order placement is simulated, not live MCP."""
    path = CONTRACT_MOCKS / "orders_place.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["mode"] == "simulated"


def test_orders_track_mock_events_follow_the_five_stage_order():
    """The mock captures the order mid-journey: a prefix of the 5-stage order."""
    path = CONTRACT_MOCKS / "orders_track.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    stages = [e["stage"] for e in payload["events"]]
    full = ["placed", "accepted", "preparing", "picked_up", "delivered_at_gate"]
    assert stages == full[: len(stages)]
    assert payload["current_stage"] == stages[-1]
    assert payload["gate_point"] == "H1 Gate A"
    assert payload["rider_label"]


def test_proposal_mock_serves_each_member_their_own_diet():
    """The hero proposal is per-member: non-veg members get non-veg dishes and
    nobody is assigned a dish outside their diet."""
    payload = json.loads((CONTRACT_MOCKS / "proposals_propose.json").read_text(encoding="utf-8"))
    status = json.loads((CONTRACT_MOCKS / "circles_status.json").read_text(encoding="utf-8"))
    diet = {sg["member_id"]: sg["diet"] for sg in status["signals"]}
    budget = {sg["member_id"]: sg["budget"] for sg in status["signals"]}
    share = {sh["member_id"]: sh["share"] for sh in payload["share_per_member"]}
    assigned = {}
    for item in payload["items"]:
        for mid in item["assigned_to"]:
            assigned[mid] = item
            if diet[mid] in ("veg", "jain"):
                assert item["diet"] in ("veg", "jain")
    for mid, d in diet.items():
        if d == "non_veg":
            assert assigned[mid]["diet"] == "non_veg"
        assert share[mid] <= budget[mid]


def test_economics_mock_has_three_sided_lines_and_is_labelled_assumed():
    payload = json.loads((CONTRACT_MOCKS / "circle_economics.json").read_text(encoding="utf-8"))
    assert payload["trips_saved"] == payload["member_count"] - 1 == 8
    assert payload["inputs_are_assumed"] is True
    assert {ln["party"] for ln in payload["waterfall"]} == {"student", "rider", "swiggy", "planet"}
    assert payload["rider_pooled_hourly"] > payload["rider_solo_hourly"]


# --------------------------------------------------------------------------
# GET /mocks/{name} serves them at runtime
# --------------------------------------------------------------------------

def test_list_mocks_endpoint():
    resp = client.get("/mocks")
    assert resp.status_code == 200
    body = resp.json()
    assert body["count"] == 14
    assert "proposals_propose" in body["mocks"]


@pytest.mark.parametrize("name", list(MOCK_MODEL_MAP.keys()))
def test_get_mock_endpoint_serves_each(name):
    resp = client.get(f"/mocks/{name}")
    assert resp.status_code == 200, resp.text
    # the served JSON must match the committed file byte-for-byte (modulo whitespace)
    committed = json.loads((CONTRACT_MOCKS / f"{name}.json").read_text())
    assert resp.json() == committed


def test_get_mock_unknown_name_returns_404():
    resp = client.get("/mocks/does_not_exist")
    assert resp.status_code == 404
    # ContractError returns the uniform ErrorBody envelope (no 'detail' wrapper)
    assert resp.json()["error"]["code"] == "mock_not_found"


# --------------------------------------------------------------------------
# Seed data loads cleanly
# --------------------------------------------------------------------------

def test_seed_restaurants_load():
    data = json.loads((SEED_DIR / "restaurants.json").read_text(encoding="utf-8"))
    restaurants = data["restaurants"]
    assert len(restaurants) >= 10, "build plan asks for ~10 seed restaurants"
    # every restaurant has the fields the MCP wrapper (M5) will need
    for r in restaurants:
        assert {"restaurant_id", "name", "cuisine", "is_veg",
                "price_for_two", "prep_time_min", "menu_id"} <= set(r.keys())


def test_seed_menus_load_and_reference_restaurants():
    restos = json.loads((SEED_DIR / "restaurants.json").read_text())["restaurants"]
    menus = json.loads((SEED_DIR / "menus.json").read_text())["menus"]
    menu_ids_in_restaurants = {r["menu_id"] for r in restos}
    # at least the restaurants we have menus for must exist in the restaurant list
    assert set(menus.keys()) <= menu_ids_in_restaurants
    for menu in menus.values():
        for item in menu["items"]:
            assert item["diet"] in {"veg", "non_veg", "eggetarian", "jain"}


def test_seed_hostels_load_with_gate_points():
    data = json.loads((SEED_DIR / "hostels.json").read_text(encoding="utf-8"))
    hostels = data["hostels"]
    assert len(hostels) >= 1
    h1 = next(h for h in hostels if h["hostel_id"] == "H1")
    assert h1["gate_point"] == "H1 Gate A"
    assert "214" in h1["rooms"], "Room 214 must exist for the hero journey"
