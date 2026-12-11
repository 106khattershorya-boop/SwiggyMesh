"""Generate contract/mocks/*.json from real Pydantic model instances.

Why generate instead of hand-write?
-----------------------------------
Hand-written mocks drift from the contract the moment a schema field changes.
This script constructs each mock by instantiating the actual Pydantic model
defined in ``app/models/schemas.py`` and dumping it. If a field is renamed or
a constraint tightens, regeneration either fails or the mock silently picks up
the new shape — both are better than shipping broken mocks to Dev B.

The scenario
------------
All mocks describe the same Friday-10-pm hero journey so the frontend can play
them back as a connected story:

    Aanya taps "I'm in" in Hostel H1 · Late Night (6 members total)
    → 6 members signal budget ₹100–200, mixed diets, "food by 10:45"
    → the REAL proposal solver picks Wow! Momo: every member gets a dish that
      fits their diet and budget (non-veg members get non-veg momos)
    → all 6 approve their shares
    → pool matched with the Floor-2 circle (same hostel, same window):
      9 students, 1 rider, 1 gate hand-off, trips_saved = 8
    → order placed (simulated), 5-stage timeline
    → 1 Instamart card + 1 Dineout card
    → economics (three-sided, assumed constants) and one agent turn

The proposal, pool, order, track, suggestions, economics and agent mocks are
captured from the real backend running the demo seed in seed/stub mode, so
they can never drift from what the API returns. Ids and timestamps are
normalised to fixed values to keep the committed JSON stable.

Run from the backend/ directory::

    python -m app.tools.seed_mocks --out ../contract/mocks

Then commit ``contract/mocks/*.json`` alongside any schema change.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from app.models import schemas as s

# Fixed timestamp for the whole scenario — DEMO_MODE must be deterministic.
# Friday 7 Dec 2026 (the plan's "Friday" for the week of 7–14 Dec) at 22:05.
SCENARIO_AT = datetime(2026, 12, 11, 22, 5, 0)
WINDOW_MINUTES = 15
CIRCLE_ID = "c_h1_late_night"
PROPOSAL_ID = "p_001"
POOL_ID = "pool_001"
ORDER_ID = "o_001"


# --------------------------------------------------------------------------
# The 6 hero members (matches docs/survey persona + the worked-example maths)
# --------------------------------------------------------------------------

MEMBERS = [
    {"member_id": "u1", "name": "Aanya",  "room": "111"},
    {"member_id": "u2", "name": "Rohan",  "room": "108"},
    {"member_id": "u3", "name": "Priya",  "room": "214"},
    {"member_id": "u4", "name": "Dev",    "room": "215"},
    {"member_id": "u5", "name": "Meera",  "room": "201"},
    {"member_id": "u6", "name": "Kabir",  "room": "301"},
]

SIGNALS = [
    {"member_id": "u1", "budget": 180, "diet": s.Diet.VEG,     "time_limit_min": 40, "craving": "something cheesy"},
    {"member_id": "u2", "budget": 150, "diet": s.Diet.NON_VEG, "time_limit_min": 35, "craving": "anything spicy"},
    {"member_id": "u3", "budget": 120, "diet": s.Diet.VEG,     "time_limit_min": 30, "craving": "parathas"},
    {"member_id": "u4", "budget": 200, "diet": s.Diet.EGGETARIAN, "time_limit_min": 45, "craving": None},
    {"member_id": "u5", "budget": 100, "diet": s.Diet.JAIN,    "time_limit_min": 30, "craving": "light dinner"},
    {"member_id": "u6", "budget": 160, "diet": s.Diet.NON_VEG, "time_limit_min": 40, "craving": "biryani"},
]


def _member_refs() -> list[s.MemberRef]:
    return [s.MemberRef(**m) for m in MEMBERS]


def _signal_acks() -> list[s.SignalAck]:
    acks = []
    for sig in SIGNALS:
        member = next(m for m in MEMBERS if m["member_id"] == sig["member_id"])
        acks.append(s.SignalAck(
            circle_id=CIRCLE_ID,
            member_id=sig["member_id"],
            budget=sig["budget"],
            diet=sig["diet"],
            time_limit_min=sig["time_limit_min"],
            craving=sig["craving"],
            signal_at=SCENARIO_AT + timedelta(minutes=2),
        ))
    return acks


# --------------------------------------------------------------------------
# Per-endpoint mock builders. Each returns a model instance.
# --------------------------------------------------------------------------


def mock_circles_create() -> s.Circle:
    return s.Circle(
        circle_id=CIRCLE_ID,
        name="Hostel H1 · Late Night",
        hostel="H1",
        floor=None,
        members=[],
        window_minutes=WINDOW_MINUTES,
        created_at=SCENARIO_AT,
    )


def mock_circles_signal() -> s.SignalAck:
    # Aanya's signal (the first "I'm in")
    return _signal_acks()[0]


def mock_circles_status() -> s.CircleStatus:
    return s.CircleStatus(
        circle_id=CIRCLE_ID,
        name="Hostel H1 · Late Night",
        members=_member_refs(),
        signals=_signal_acks(),
        is_open=True,
        window_closes_at=SCENARIO_AT + timedelta(minutes=WINDOW_MINUTES),
    )


def mock_proposals_approve() -> s.ApproveAck:
    return s.ApproveAck(
        proposal_id=PROPOSAL_ID,
        approvals={m["member_id"]: True for m in MEMBERS},
        ready_to_place=True,
    )


# --------------------------------------------------------------------------
# Real-flow captures (proposal → pool → order → track → suggestions → economics
# → agent). Run once against the demo seed and cached for the build.
# --------------------------------------------------------------------------

def _capture_real_flow() -> dict[str, dict]:
    """Drive the hero journey through the real API (demo seed, seed MCP, stub LLM)."""
    from fastapi.testclient import TestClient

    from app.main import app
    from app.services.demo_seed import seed_demo_state
    from app.store.memory import get_store
    from app.tools import llm_client as _llm
    from app.config import get_settings
    from app.services.suggestions import SuggestionGenerator
    from app.tools.mcp_client import _SEED_ORDERS, reset_seed_state

    get_store().reset()
    reset_seed_state()
    seed_demo_state()
    _llm._client = _llm.LLMClient(mode="stub")  # deterministic agent text

    c = TestClient(app)  # no context manager → lifespan (and its reseed) not run
    out: dict[str, dict] = {}

    prop = c.post(f"/circles/{CIRCLE_ID}/propose").json()
    # The alternative ("switch to Sri Udupi Park") — then re-propose the
    # original so the stored proposal (used by approve/pool) is the base one.
    alt_id = (prop.get("alternative") or {}).get("restaurant_id")
    alt = c.post(f"/circles/{CIRCLE_ID}/propose", json={"restaurant_id": alt_id}).json() if alt_id else None
    prop = c.post(f"/circles/{CIRCLE_ID}/propose").json()
    pid = prop["proposal_id"]
    for m in MEMBERS:
        c.post(f"/proposals/{pid}/approve", json={"member_id": m["member_id"], "approved": True})
    menus = {}
    for rid in {prop["restaurant_id"], (alt or {}).get("restaurant_id")} - {None}:
        menus[f"menu_{rid}"] = c.get(f"/restaurants/{rid}/menu").json()
    pool = c.post("/pools/match", json={"circle_id": CIRCLE_ID, "proposal_id": pid}).json()
    placed = c.post(f"/orders/{pool['pool_id']}/place").json()
    # Show the tracking mock mid-journey (preparing): age the simulated order
    # by two stages so the capture is deterministic.
    step = get_settings().seed_track_step_seconds
    _SEED_ORDERS[placed["order_id"]]["placed_ts"] -= 2 * step + 0.5
    track = c.get(f"/orders/{placed['order_id']}/track").json()
    sugg = SuggestionGenerator(get_store()).generate(CIRCLE_ID, now=SCENARIO_AT).model_dump(mode="json")
    econ = c.get(f"/circles/{CIRCLE_ID}/economics").json()
    # A fresh agent turn on a fresh seed so the circle isn't already ordered.
    get_store().reset()
    reset_seed_state()
    seed_demo_state()
    agent = c.post(
        f"/circles/{CIRCLE_ID}/agent",
        json={"member_id": "u1", "message": "veg, under 150, food by 10:45", "history": []},
    ).json()

    # ---- normalise ids / timestamps so regenerating yields identical files
    def iso(minutes: int) -> str:
        return (SCENARIO_AT + timedelta(minutes=minutes)).isoformat()

    def fix_proposal(p: dict | None) -> None:
        if p:
            p["proposal_id"] = PROPOSAL_ID
            p["created_at"] = iso(3)

    fix_proposal(prop)
    fix_proposal(alt)
    pool["matched_at"] = iso(4)
    placed["order_id"] = ORDER_ID
    for e in track["events"]:
        e["occurred_at"] = iso(5 + 2 * track["events"].index(e))
    track["order_id"] = ORDER_ID
    track["rider_label"] = "Rider RA-214"
    fix_proposal(agent.get("proposal"))
    if agent.get("order_id"):
        agent["order_id"] = ORDER_ID
    out.update(
        proposals_propose=prop, proposals_propose_alt=alt, pools_match=pool, orders_place=placed,
        orders_track=track, suggestions=sugg, circle_economics=econ,
        agent_turn=agent,
    )
    out.update(menus)
    return out


_REAL_MODELS = {
    "menu": s.RestaurantMenuOut,
    "proposals_propose": s.Proposal,
    "proposals_propose_alt": s.Proposal,
    "pools_match": s.Pool,
    "orders_place": s.PlaceAck,
    "orders_track": s.TrackTimeline,
    "suggestions": s.Suggestions,
    "circle_economics": s.PoolEconomics,
    "agent_turn": s.AgentTurnOut,
}


# Map of mock name → builder. GET /mocks/{name} serves these.
MOCKS: dict[str, Any] = {
    "circles_create":      mock_circles_create,
    "circles_signal":      mock_circles_signal,
    "circles_status":      mock_circles_status,
    "proposals_approve":   mock_proposals_approve,
}
# Captured from the real backend (see _capture_real_flow): proposals_propose,
# pools_match, orders_place, orders_track, suggestions, circle_economics,
# agent_turn. 11 mocks in total.


def build_all() -> dict[str, dict]:
    """Build every mock, returning {name: json_dict}. Raises if any model fails."""
    out = {}
    for name, builder in MOCKS.items():
        instance = builder()
        # Round-trip through the model so the dumped dict is exactly what the
        # API would return (enums as strings, datetimes as ISO, etc.).
        out[name] = instance.model_dump(mode="json")
    for name, payload in _capture_real_flow().items():
        # Validate against the contract model, then dump the validated shape.
        model = _REAL_MODELS["menu"] if name.startswith("menu_") else _REAL_MODELS[name]
        out[name] = model.model_validate(payload).model_dump(mode="json")
    return dict(sorted(out.items()))


def write_all(output_dir: Path) -> int:
    output_dir.mkdir(parents=True, exist_ok=True)
    built = build_all()
    for name, payload in built.items():
        path = output_dir / f"{name}.json"
        path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"  wrote {path} ({path.stat().st_size} bytes)")
    print(f"\n{len(built)} mocks written to {output_dir}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate contract/mocks/*.json from model instances.")
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("../contract/mocks"),
        help="Output directory (default: ../contract/mocks, relative to backend/)",
    )
    args = parser.parse_args(argv)
    return write_all(args.out)


if __name__ == "__main__":
    sys.exit(main())
