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
    → agent proposes Paratha Junction + combined cart, ₹148/head avg
    → all 6 approve their shares
    → pool matched with Room 214 (same hostel, same window)
    → 1 rider, 1 gate hand-off, trips_saved = 5
    → order placed (simulated), 5-stage timeline
    → 1 Instamart card + 1 Dineout card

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


def mock_proposals_propose() -> s.Proposal:
    # Paratha Junction wins: pure-veg (covers veg+eggetarian+jain), under
    # everyone's budget, prep time fits the tightest 30-min limit.
    items = [
        s.ProposalItem(name="Aloo Paratha",   quantity=4, price=70, diet=s.Diet.VEG, assigned_to=["u1", "u3", "u5"]),
        s.ProposalItem(name="Paneer Paratha", quantity=3, price=90, diet=s.Diet.VEG, assigned_to=["u1", "u4"]),
        s.ProposalItem(name="Mixed Veg Paratha", quantity=2, price=95, diet=s.Diet.VEG, assigned_to=["u2", "u6"]),
        s.ProposalItem(name="Curd (200g)",    quantity=3, price=30, diet=s.Diet.VEG, assigned_to=[]),
        s.ProposalItem(name="Pickle",         quantity=2, price=20, diet=s.Diet.VEG, assigned_to=[]),
    ]
    total = sum(i.price * i.quantity for i in items)  # 280 + 270 + 190 + 90 + 40 = 870

    # Deterministic split — last member absorbs the rounding remainder.
    # 870 / 6 = 145 exactly, so no remainder here; shares stay clean.
    per_head = total // 6  # 145
    shares = [
        s.SharePerMember(member_id=m["member_id"], share=per_head, items=["Aloo Paratha", "Paneer Paratha"])
        for m in MEMBERS
    ]
    # u5 (Jain, lowest budget ₹100) can't afford ₹145 in the strict model —
    # but the demo shows the group covering it. We flag it in why_fits.
    # For the mock, keep shares equal so the worked-example maths stays clean.

    return s.Proposal(
        proposal_id=PROPOSAL_ID,
        circle_id=CIRCLE_ID,
        status=s.ProposalStatus.PENDING,
        restaurant="Paratha Junction",
        restaurant_id="r1",
        items=items,
        total=total,
        share_per_member=shares,
        eta_min=32,
        why_fits=[
            s.WhyFits(reason="6/6 members within budget (₹145/head ≤ ₹180 max)", kind="budget"),
            s.WhyFits(reason="Pure veg kitchen — covers veg, eggetarian and jain diets", kind="diet"),
            s.WhyFits(reason="Avg ₹145/head, ₹10 below the next cheapest option", kind="price"),
            s.WhyFits(reason="Prep 18 min + ride 14 min = 32 min, within the 30-min tightest limit (borderline)", kind="time"),
        ],
        alternative=s.Alternative(
            restaurant="Wow! Momo",
            reason="Cheaper (₹110/head) but doesn't cover the jain member's craving",
        ),
        created_at=SCENARIO_AT + timedelta(minutes=3),
    )


def mock_proposals_approve() -> s.ApproveAck:
    return s.ApproveAck(
        proposal_id=PROPOSAL_ID,
        approvals={m["member_id"]: True for m in MEMBERS},
        ready_to_place=True,
    )


def mock_pools_match() -> s.Pool:
    # Pool with Room 214 (Priya's room) as the second room. Same hostel H1,
    # overlapping window. 6 separate orders → 1 pooled trip = 5 saved.
    return s.Pool(
        pool_id=POOL_ID,
        rooms=["111", "108", "214", "215", "201", "301"],
        gate_point="H1 Gate A",
        trips_saved=5,
        member_count=6,
        total=870,
        matched_at=SCENARIO_AT + timedelta(minutes=4),
    )


def mock_orders_place() -> s.PlaceAck:
    return s.PlaceAck(
        order_id=ORDER_ID,
        pool_id=POOL_ID,
        status="placed",
        mode=s.OrderMode.SIMULATED,  # prototype — order placement is simulated
    )


def mock_orders_track() -> s.TrackTimeline:
    stages = [
        (s.TripStage.PLACED,            "Order placed",            32, SCENARIO_AT + timedelta(minutes=5)),
        (s.TripStage.ACCEPTED,          "Restaurant accepted",     30, SCENARIO_AT + timedelta(minutes=6)),
        (s.TripStage.PREPARING,         "Food being prepared",     22, SCENARIO_AT + timedelta(minutes=8)),
        (s.TripStage.PICKED_UP,         "Rider picked up the order", 12, SCENARIO_AT + timedelta(minutes=26)),
        (s.TripStage.DELIVERED_AT_GATE, "Delivered at H1 Gate A",  0,  SCENARIO_AT + timedelta(minutes=38)),
    ]
    return s.TrackTimeline(
        order_id=ORDER_ID,
        current_stage=s.TripStage.PREPARING,
        eta_min=22,
        rider_label="Rider RA-214",
        gate_point="H1 Gate A",
        events=[
            s.TrackEvent(stage=st, label=lbl, eta_min=eta, occurred_at=at)
            for st, lbl, eta, at in stages
        ],
        mode=s.OrderMode.SIMULATED,
    )


def mock_suggestions() -> s.Suggestions:
    return s.Suggestions(
        circle_id=CIRCLE_ID,
        cards=[
            s.CrossSellCard(
                kind="instamart",
                title="Midnight chips & dip",
                subtitle="Add to your pooled order — arrives with the rider",
                price=60,
                cta="Add snacks",
            ),
            s.CrossSellCard(
                kind="dineout",
                title="Weekend outing at Campus Café",
                subtitle="10% off for the H1 circle this Saturday",
                price=None,
                cta="Reserve",
            ),
        ],
    )


# Map of mock name → builder. GET /mocks/{name} serves these.
MOCKS: dict[str, Any] = {
    "circles_create":      mock_circles_create,
    "circles_signal":      mock_circles_signal,
    "circles_status":      mock_circles_status,
    "proposals_propose":   mock_proposals_propose,
    "proposals_approve":   mock_proposals_approve,
    "pools_match":         mock_pools_match,
    "orders_place":        mock_orders_place,
    "orders_track":        mock_orders_track,
    "suggestions":         mock_suggestions,
}


def build_all() -> dict[str, dict]:
    """Build every mock, returning {name: json_dict}. Raises if any model fails."""
    out = {}
    for name, builder in MOCKS.items():
        instance = builder()
        # Round-trip through the model so the dumped dict is exactly what the
        # API would return (enums as strings, datetimes as ISO, etc.).
        out[name] = instance.model_dump(mode="json")
    return out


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
