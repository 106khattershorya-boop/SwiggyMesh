"""DEMO_MODE seeder.

When ``DEMO_MODE=true``, the app boots with a pre-built circle so the demo
video runs deterministically without anyone having to tap "create circle"
first. The seeded circle matches the Friday-10-pm hero journey used by the
mock generator (``app.tools.seed_mocks``) — same circle id, same members,
same signal window.

This module is import-safe: importing it does NOT touch the store. Call
``seed_if_demo_mode()`` from the app lifespan (see ``app.main``).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.config import get_settings
from app.models.schemas import (
    Alternative, Diet, MemberRef, Proposal, ProposalItem, ProposalStatus,
    SharePerMember, SignalAck, WhyFits,
)
from app.store.memory import CircleRecord, get_store

# Fixed demo timestamp — Friday 11 Dec 2026, 22:05. Same as the mock generator.
DEMO_AT = datetime(2026, 12, 11, 22, 5, 0, tzinfo=timezone.utc)
DEMO_CIRCLE_ID = "c_h1_late_night"
DEMO_WINDOW_MINUTES = 15

# A second circle in the SAME hostel (H1), signalled in the same window, so
# /pools/match on the hero circle finds a real pool and the demo shows actual
# trips_saved (>0) instead of a pool-of-one. Three members, smaller budgets.
DEMO_POOL_CIRCLE_ID = "c_h1_floor2"
DEMO_POOL_MEMBERS = [
    MemberRef(member_id="p1", name="Isha",  room="208"),
    MemberRef(member_id="p2", name="Arjun", room="210"),
    MemberRef(member_id="p3", name="Tara",  room="212"),
]
DEMO_POOL_SIGNALS = [
    SignalAck(circle_id=DEMO_POOL_CIRCLE_ID, member_id="p1", budget=140,
              diet=Diet.VEG,        time_limit_min=40, craving="paratha",
              signal_at=DEMO_AT + timedelta(minutes=2, seconds=15)),
    SignalAck(circle_id=DEMO_POOL_CIRCLE_ID, member_id="p2", budget=130,
              diet=Diet.NON_VEG,    time_limit_min=35, craving="chicken",
              signal_at=DEMO_AT + timedelta(minutes=3, seconds=15)),
    SignalAck(circle_id=DEMO_POOL_CIRCLE_ID, member_id="p3", budget=110,
              diet=Diet.VEG,        time_limit_min=30, craving="light",
              signal_at=DEMO_AT + timedelta(minutes=4, seconds=15)),
]

DEMO_MEMBERS = [
    MemberRef(member_id="u1", name="Aanya", room="111"),
    MemberRef(member_id="u2", name="Rohan", room="108"),
    MemberRef(member_id="u3", name="Priya", room="214"),
    MemberRef(member_id="u4", name="Dev",   room="215"),
    MemberRef(member_id="u5", name="Meera", room="201"),
    MemberRef(member_id="u6", name="Kabir", room="301"),
]

# Budgets/diets match the mock generator so the demo and the mocks agree.
DEMO_SIGNALS = [
    SignalAck(circle_id=DEMO_CIRCLE_ID, member_id="u1", budget=180,
              diet=Diet.VEG,        time_limit_min=40, craving="something cheesy",
              signal_at=DEMO_AT + timedelta(minutes=2)),
    SignalAck(circle_id=DEMO_CIRCLE_ID, member_id="u2", budget=150,
              diet=Diet.NON_VEG,    time_limit_min=35, craving="anything spicy",
              signal_at=DEMO_AT + timedelta(minutes=2, seconds=30)),
    SignalAck(circle_id=DEMO_CIRCLE_ID, member_id="u3", budget=120,
              diet=Diet.VEG,        time_limit_min=30, craving="parathas",
              signal_at=DEMO_AT + timedelta(minutes=3)),
    SignalAck(circle_id=DEMO_CIRCLE_ID, member_id="u4", budget=200,
              diet=Diet.EGGETARIAN, time_limit_min=45, craving=None,
              signal_at=DEMO_AT + timedelta(minutes=3, seconds=30)),
    SignalAck(circle_id=DEMO_CIRCLE_ID, member_id="u5", budget=100,
              diet=Diet.JAIN,       time_limit_min=30, craving="light dinner",
              signal_at=DEMO_AT + timedelta(minutes=4)),
    SignalAck(circle_id=DEMO_CIRCLE_ID, member_id="u6", budget=160,
              diet=Diet.NON_VEG,    time_limit_min=40, craving="biryani",
              signal_at=DEMO_AT + timedelta(minutes=4, seconds=30)),
]


def _build_demo_record() -> CircleRecord:
    """Build the demo hero circle record. Window stays open (closes_at in the
    future relative to DEMO_AT, but real now may be later — that's fine for demo)."""
    return CircleRecord(
        circle_id=DEMO_CIRCLE_ID,
        name="Hostel H1 · Late Night",
        hostel="H1",
        floor=None,
        members=list(DEMO_MEMBERS),
        window_minutes=DEMO_WINDOW_MINUTES,
        created_at=DEMO_AT,
        signals=list(DEMO_SIGNALS),
        # Open the window at the first signal; closes 15 min later.
        window_closes_at=DEMO_AT + timedelta(minutes=2 + DEMO_WINDOW_MINUTES),
    )


def _build_demo_pool_record() -> CircleRecord:
    """Build the second H1 circle so the hero circle has someone to pool with.

    Same hostel, overlapping window → /pools/match returns trips_saved >= 1.
    """
    return CircleRecord(
        circle_id=DEMO_POOL_CIRCLE_ID,
        name="Hostel H1 · Floor 2",
        hostel="H1",
        floor="2",
        members=list(DEMO_POOL_MEMBERS),
        window_minutes=DEMO_WINDOW_MINUTES,
        created_at=DEMO_AT + timedelta(seconds=30),
        signals=list(DEMO_POOL_SIGNALS),
        window_closes_at=DEMO_AT + timedelta(minutes=2, seconds=15 + DEMO_WINDOW_MINUTES),
    )


def _build_partner_proposal() -> Proposal:
    """Deterministic proposal for the pool partner (same restaurant as the hero
    circle's winning proposal, Wow! Momo), so the pooled order has a real cart
    and the pool total / member count / economics all describe the same people.
    """
    items = [
        ProposalItem(name="Fried Veg Momos (6 pc)", quantity=1, price=110, diet=Diet.VEG, assigned_to=["p1"]),
        ProposalItem(name="Steamed Chicken Momos (6 pc)", quantity=1, price=130, diet=Diet.NON_VEG, assigned_to=["p2"]),
        ProposalItem(name="Steamed Veg Momos (6 pc)", quantity=1, price=90, diet=Diet.VEG, assigned_to=["p3"]),
    ]
    return Proposal(
        proposal_id="p_demo_floor2",
        circle_id=DEMO_POOL_CIRCLE_ID,
        status=ProposalStatus.PENDING,
        restaurant="Wow! Momo",
        restaurant_id="r6",
        items=items,
        total=330,
        share_per_member=[
            SharePerMember(member_id="p1", share=110, items=["Fried Veg Momos (6 pc)"]),
            SharePerMember(member_id="p2", share=130, items=["Steamed Chicken Momos (6 pc)"]),
            SharePerMember(member_id="p3", share=90, items=["Steamed Veg Momos (6 pc)"]),
        ],
        eta_min=30,
        why_fits=[
            WhyFits(reason="3/3 members within budget (₹110/head ≤ ₹140 max)", kind="budget"),
            WhyFits(reason="Mixed menu: 1 non-veg member gets non-veg, 2 veg members get veg dishes", kind="diet"),
            WhyFits(reason="Same restaurant as the Late Night circle, so one rider carries both carts", kind="price"),
            WhyFits(reason="Prep 16 min + ride 14 min = 30 min, within the 30-min tightest limit (borderline)", kind="time"),
        ],
        alternative=Alternative(restaurant="Sri Udupi Park", reason="Cheaper (₹69/head) but less craving coverage"),
        created_at=DEMO_AT + timedelta(minutes=5),
    )


def _shift(rec: CircleRecord, delta: timedelta) -> CircleRecord:
    from dataclasses import replace

    return replace(
        rec,
        created_at=rec.created_at + delta,
        window_closes_at=rec.window_closes_at + delta if rec.window_closes_at else None,
        signals=[sg.model_copy(update={"signal_at": sg.signal_at + delta}) for sg in rec.signals],
    )


def seed_demo_state() -> None:
    """Seed the hero circle + pool partner (with its proposal), regardless of
    the DEMO_MODE flag. Used by ``seed_if_demo_mode`` and by the mock generator.

    With DEMO_MODE=true the seeded timeline is moved so that "now" lands 4.5
    minutes after the first signal — the pooling window then shows about 12:30
    left whenever the demo is (re)started, instead of the fixed Dec-11 time
    (which would already be in the past on another day). Without DEMO_MODE
    (tests, mock generation) the timestamps stay fixed and deterministic.
    """
    from app.config import get_settings

    delta = timedelta(0)
    if get_settings().demo_mode:
        delta = datetime.now(timezone.utc) - timedelta(minutes=4, seconds=30) - DEMO_AT
    store = get_store()
    store.seed_demo_circle(_shift(_build_demo_record(), delta))
    store.seed_demo_circle(_shift(_build_demo_pool_record(), delta))
    partner = _build_partner_proposal()
    store.set_proposal(DEMO_POOL_CIRCLE_ID, partner.model_copy(update={"created_at": partner.created_at + delta}))


def seed_if_demo_mode() -> bool:
    """Seed the demo circles if DEMO_MODE is on. Returns True if it seeded.

    Safe to call on every boot. In DEMO_MODE the seed is always fresh, so
    the demo video starts from the same state every run. Seeds TWO circles
    in hostel H1 so pooling has a real partner; the hero circle is
    ``c_h1_late_night``.
    """
    settings = get_settings()
    if not settings.demo_mode:
        return False
    seed_demo_state()
    return True
