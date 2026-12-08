"""Contract tests — the schema IS the contract, so it must round-trip cleanly.

These tests do not exercise any business logic (that comes in M4+). They prove
that every model the build plan lists exists, validates, and is exposed in the
OpenAPI document Dev B will code against.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models import schemas as s

client = TestClient(app)


# --------------------------------------------------------------------------
# The eight+ endpoints exist in the OpenAPI document
# --------------------------------------------------------------------------

EXPECTED_PATHS = [
    "/health",
    "/circles",
    "/circles/{circle_id}/signal",
    "/circles/{circle_id}/status",
    "/circles/{circle_id}/propose",
    "/proposals/{proposal_id}/approve",
    "/pools/match",
    "/orders/{pool_id}/place",
    "/orders/{order_id}/track",
    "/suggestions/{circle_id}",
]


def test_openapi_is_served():
    resp = client.get("/openapi.json")
    assert resp.status_code == 200
    schema = resp.json()
    assert schema["info"]["title"] == "Swiggy Circles API"
    for path in EXPECTED_PATHS:
        assert path in schema["paths"], f"missing {path} in OpenAPI"


def test_stub_endpoints_return_501_until_m4():
    """All 9 contract endpoints exist as routes but return 501 (real logic in M4+)."""
    # one representative call per endpoint shape
    cases = [
        ("post", "/circles", {"name": "H1", "hostel": "H1"}),
        ("post", "/circles/c1/signal", {
            "member_id": "m1", "budget": 100, "diet": "veg", "time_limit_min": 30,
        }),
        ("get", "/circles/c1/status", None),
        ("post", "/circles/c1/propose", None),
        ("post", "/proposals/p1/approve", {"member_id": "m1", "approved": True}),
        ("post", "/pools/match", {"circle_id": "c1", "proposal_id": "p1"}),
        ("post", "/orders/pool1/place", None),
        ("get", "/orders/o1/track", None),
        ("get", "/suggestions/c1", None),
    ]
    for method, path, body in cases:
        call = getattr(client, method)
        resp = call(path, json=body) if body is not None else call(path)
        assert resp.status_code == 501, f"{method.upper()} {path} -> {resp.status_code}"
        assert resp.json()["error"]["code"] == "not_implemented"


# --------------------------------------------------------------------------
# Enums
# --------------------------------------------------------------------------


def test_diet_enum_has_required_values():
    assert {e.value for e in s.Diet} == {"veg", "non_veg", "eggetarian", "jain"}


def test_order_mode_enum_distinguishes_live_and_simulated():
    assert s.OrderMode.LIVE.value == "live"
    assert s.OrderMode.SIMULATED.value == "simulated"


def test_trip_stage_enum_is_ordered():
    stages = [e.value for e in s.TripStage]
    assert stages == [
        "placed",
        "accepted",
        "preparing",
        "picked_up",
        "delivered_at_gate",
    ]


# --------------------------------------------------------------------------
# Model validation — representative happy + sad paths
# --------------------------------------------------------------------------


def test_signal_in_validates_minimum_budget():
    sig = s.SignalIn(
        member_id="m1", budget=0, diet=s.Diet.VEG, time_limit_min=30, craving=None
    )
    assert sig.budget == 0


def test_signal_in_rejects_negative_budget():
    with pytest.raises(Exception):
        s.SignalIn(
            member_id="m1", budget=-5, diet=s.Diet.VEG, time_limit_min=30
        )


def test_signal_in_rejects_unknown_diet():
    with pytest.raises(Exception):
        s.SignalIn(member_id="m1", budget=100, diet="vegan", time_limit_min=30)


def test_signal_in_enforces_time_limit_bounds():
    with pytest.raises(Exception):
        s.SignalIn(member_id="m1", budget=100, diet=s.Diet.VEG, time_limit_min=2)
    with pytest.raises(Exception):
        s.SignalIn(member_id="m1", budget=100, diet=s.Diet.VEG, time_limit_min=200)


def test_circle_create_defaults_window_to_15():
    c = s.CircleCreate(name="H1 Late Night", hostel="H1")
    assert c.window_minutes == 15


# --------------------------------------------------------------------------
# extra="forbid" — contract drift must fail loudly, not silently
# --------------------------------------------------------------------------

# Every request body must reject unknown fields. This is the guard that
# catches "Dev A added a field, Dev B didn't update" before the demo.
# (An earlier draft defined an ORMBase with extra="forbid" but every model
# inherited plain BaseModel instead — this test block exists to prevent
# that regression.)


@pytest.mark.parametrize(
    "model, valid_kwargs",
    [
        (s.CircleCreate, {"name": "H1", "hostel": "H1"}),
        (s.SignalIn, {
            "member_id": "m1", "budget": 100,
            "diet": s.Diet.VEG, "time_limit_min": 30,
        }),
        (s.ApproveIn, {"member_id": "m1", "approved": True}),
        (s.PoolMatchIn, {"circle_id": "c1", "proposal_id": "p1"}),
    ],
)
def test_request_bodies_reject_unknown_fields(model, valid_kwargs):
    # baseline: valid input constructs fine
    obj = model(**valid_kwargs)
    assert obj is not None
    # adding an unknown field must raise (extra="forbid")
    bad = {**valid_kwargs, "rogue_field": "nope"}
    with pytest.raises(Exception):
        model(**bad)


def test_unknown_field_rejected_at_http_boundary():
    """Live proof: POST /circles with an extra field → 422, not 501."""
    resp = client.post(
        "/circles",
        json={"name": "H1", "hostel": "H1", "rogue_field": "nope"},
    )
    # 422 = pydantic rejected the body before the route ran.
    # If this is 501, the route swallowed the extra field — a regression.
    assert resp.status_code == 422, resp.text


def test_proposal_status_enum_includes_no_fit():
    assert s.ProposalStatus.NO_FIT.value == "no_fit"


def _pool_kwargs(**overrides):
    base = dict(
        pool_id="p1",
        rooms=["214"],
        gate_point="H1 Gate A",
        trips_saved=0,
        member_count=1,
        total=0,
        matched_at="2026-12-07T22:05:00",
    )
    base.update(overrides)
    return base


def test_pool_accepts_zero_trips_saved():
    p = s.Pool(**_pool_kwargs(trips_saved=0))
    assert p.trips_saved == 0


def test_pool_rejects_negative_trips_saved():
    # construct a fresh model so the ge=0 constraint actually runs
    # (model_copy(update=...) skips re-validation in pydantic v2)
    with pytest.raises(Exception):
        s.Pool(**_pool_kwargs(trips_saved=-1))


def test_place_ack_requires_mode():
    with pytest.raises(Exception):
        s.PlaceAck(order_id="o1", pool_id="p1", status="placed")  # missing mode


def test_track_timeline_requires_mode():
    with pytest.raises(Exception):
        s.TrackTimeline(
            order_id="o1",
            current_stage=s.TripStage.PLACED,
            eta_min=10,
            gate_point="H1 Gate A",
            events=[],
        )  # missing mode


def test_cross_sell_card_kind_is_free_string():
    card = s.CrossSellCard(
        kind="instamart", title="Midnight chips", subtitle="Add to your order", cta="Add"
    )
    assert card.kind == "instamart"


def test_error_body_shape():
    err = s.ErrorBody(error={"code": "not_found", "message": "no such circle"})
    assert err.error["code"] == "not_found"


# --------------------------------------------------------------------------
# OpenAPI export tool runs without error
# --------------------------------------------------------------------------


def test_dump_openapi_writes_yaml(tmp_path):
    from app.tools.dump_openapi import dump

    out = tmp_path / "openapi.yaml"
    rc = dump(out)
    assert rc == 0
    assert out.exists() and out.stat().st_size > 0
    text = out.read_text(encoding="utf-8")
    assert "Swiggy Circles API" in text
    assert "/health" in text
