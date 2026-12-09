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
from app.models.schemas import Diet, MemberRef, SignalAck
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
    store = get_store()
    store.seed_demo_circle(_build_demo_record())
    store.seed_demo_circle(_build_demo_pool_record())
    return True
