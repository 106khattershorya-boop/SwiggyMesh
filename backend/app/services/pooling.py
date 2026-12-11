"""Pooling module — match circles in the same hostel into one delivery.

M8. The matcher takes one circle (the "anchor") and finds every OTHER circle
in the same hostel whose pooling window still overlaps the anchor's. Those
circles combine into one Pool: one rider, one gate hand-off, multiple drops.

Why same-hostel?
    A pooled delivery only saves a trip if the drops are walkable from one
    gate. Same hostel = same gate point = one rider hand-off. Cross-hostel
    pooling would need a second rider and kills the savings, so we don't.

Why overlapping window?
    A circle whose window already closed has either placed or abandoned —
    it can't join a fresh pool. We match circles whose windows still have
    time left AND overlap each other (so the rider isn't waiting on a
    circle that won't be ready for 30 more minutes).

trips_saved:
    (number of members in the pool) − 1. Without pooling every member
    would have ordered separately; pooled, the whole group shares ONE
    delivery trip to the gate point. A pool of one member saves zero trips.
    This is the metric the demo video leads with ("8 trips saved") and it is
    the same definition the economics endpoint uses.

gate_point:
    Read from data/seed/hostels.json so it matches the tracking screen's
    label. Falls back to "{hostel} Gate" if the hostel isn't in the seed.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

from app.models.schemas import Pool
from app.store.memory import CircleRecord, MemoryStore


# --------------------------------------------------------------------------
# Gate point lookup
# --------------------------------------------------------------------------

_HOSTELS_CACHE: Optional[dict] = None


def _hostels_data() -> dict:
    """Load and cache data/seed/hostels.json."""
    global _HOSTELS_CACHE
    if _HOSTELS_CACHE is None:
        path = Path(__file__).resolve().parents[2] / "data" / "seed" / "hostels.json"
        try:
            _HOSTELS_CACHE = json.loads(path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            _HOSTELS_CACHE = {"hostels": []}
    return _HOSTELS_CACHE


def gate_point_for_hostel(hostel: str) -> str:
    """The canonical gate hand-off point for a hostel."""
    for h in _hostels_data().get("hostels", []):
        if h.get("hostel_id") == hostel:
            return h.get("gate_point", f"{hostel} Gate")
    return f"{hostel} Gate"


def reset_hostels_cache() -> None:
    """Drop the cached hostels data (tests)."""
    global _HOSTELS_CACHE
    _HOSTELS_CACHE = None


# --------------------------------------------------------------------------
# Window overlap
# --------------------------------------------------------------------------

def windows_overlap(a: CircleRecord, b: CircleRecord, now: datetime) -> bool:
    """True if both circles' pooling windows are still open AND overlap.

    Two windows overlap if both are still open (close in the future) and
    the earlier-closing one closes after the later-opening one opened. In
    practice for a prototype: both still open is enough — they'll be ready
    around the same time.
    """
    if not a.is_open(now) or not b.is_open(now):
        return False
    # Both open is sufficient for the prototype. A tighter check would
    # compare window_closes_at vs created_at, but our windows are short
    # (10-15 min) and circles in the same hostel signal around the same
    # time, so both-open is the right approximation.
    return True


# --------------------------------------------------------------------------
# Matcher
# --------------------------------------------------------------------------

class PoolMatcher:
    """Finds poolable circles for an anchor circle and builds the Pool.

    Construct with the store; call :meth:`match` with the anchor circle id.
    """

    def __init__(self, store: MemoryStore) -> None:
        self.store = store

    def match(self, anchor_circle_id: str, proposal_id: str, window_minutes: int = 15) -> Pool:
        """Build a Pool anchored on ``anchor_circle_id``.

        Gathers every circle in the same hostel whose window is still open
        (including the anchor). Each circle contributes its proposal's total
        (circles without an approved proposal contribute ₹0 — they join the
        pool but haven't finalised their cart yet).

        Tags every matched circle with the new pool_id in the store so the
        place step can find them.
        """
        now = datetime.now(timezone.utc)
        anchor = self.store.get_circle(anchor_circle_id)
        if anchor is None:
            raise KeyError(anchor_circle_id)

        # Sanity: the anchor's proposal_id should match what's stored.
        # (We don't hard-fail if it doesn't — the caller may have a stale id
        # — but we use the stored proposal for the total.)
        anchor_proposal = self.store.get_proposal(anchor_circle_id)

        # Find poolable circles: same hostel, window still open, not the anchor.
        poolable: List[CircleRecord] = [anchor]
        for other in self.store.list_circles():
            if other.circle_id == anchor.circle_id:
                continue
            if other.hostel != anchor.hostel:
                continue
            if not windows_overlap(anchor, other, now):
                continue
            poolable.append(other)

        # Aggregate.
        rooms: List[str] = []
        member_count = 0
        order_units = 0  # each circle counts as at least one order
        total = 0
        for c in poolable:
            # Collect room numbers from members (fall back to circle id).
            for m in c.members:
                rooms.append(m.room or c.circle_id[-4:])
            n_members = len(c.signals) or len(c.members)
            member_count += n_members
            order_units += max(1, n_members)
            p = self.store.get_proposal(c.circle_id)
            if p is not None and p.total:
                total += p.total

        trips_saved = max(0, order_units - 1)
        pool_id = f"pool_{anchor.circle_id[-6:]}_{len(poolable)}"

        # Tag every circle with its pool_id so /orders/{pool_id}/place and
        # the agent's place node can find the pool's members.
        for c in poolable:
            self.store.set_pool_id(c.circle_id, pool_id)

        return Pool(
            pool_id=pool_id,
            rooms=rooms,
            gate_point=gate_point_for_hostel(anchor.hostel),
            trips_saved=trips_saved,
            member_count=member_count,
            total=total,
            matched_at=now,
        )


# --------------------------------------------------------------------------
# Module-level accessor
# --------------------------------------------------------------------------

_matcher: Optional[PoolMatcher] = None


def get_matcher() -> PoolMatcher:
    """Return a process-wide matcher bound to the singleton store."""
    global _matcher
    if _matcher is None:
        _matcher = PoolMatcher(get_store_singleton())
    return _matcher


# Avoid a circular import at module load: import get_store lazily.
def get_store_singleton() -> MemoryStore:
    from app.store.memory import get_store
    return get_store()


def reset_matcher() -> None:
    """Drop the cached matcher (tests)."""
    global _matcher
    _matcher = None
    reset_hostels_cache()
