"""Thread-safe in-memory store.

This is the prototype's persistence layer — a single module-level dict guarded
by a lock, exposed via :func:`get_store`. Production would swap this for Redis
or Postgres; the interface here (``create_circle``, ``get_circle``,
``add_signal`` …) is what stays stable.

Why in-memory?
    The demo runs on one process. We need just enough state to walk the
    Friday-10-pm journey end to end: create a circle, collect signals, read
    them back. No persistence across restarts is required — DEMO_MODE reseeds
    on boot (see ``app.main``).

Thread safety:
    FastAPI runs sync handlers in a threadpool, so two requests can touch the
    store at once. Every mutation goes through ``_lock``. Reads are cheap dict
    lookups and don't strictly need the lock, but we hold it anyway so a
    signal can't appear half-written in a status response.
"""
from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Dict, List, Optional

from app.models.schemas import CircleCreate, MemberRef, SignalAck

if TYPE_CHECKING:
    from app.models.schemas import Proposal


def _now() -> datetime:
    """UTC-aware now. Stored datetimes are always tz-aware to avoid surprises."""
    return datetime.now(timezone.utc)


def _new_id(prefix: str) -> str:
    """Short, human-readable id with a prefix, e.g. 'c_a1b2c3'."""
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


@dataclass
class CircleRecord:
    """Internal representation of a circle. The API layer maps this to ``Circle``."""

    circle_id: str
    name: str
    hostel: str
    floor: Optional[str]
    members: List[MemberRef] = field(default_factory=list)
    window_minutes: int = 15
    created_at: datetime = field(default_factory=_now)
    signals: List[SignalAck] = field(default_factory=list)
    # The latest proposal generated for this circle. None until /propose runs.
    proposal: Optional["Proposal"] = None  # type: ignore[name-defined]
    # When the pooling window closes. Set on first signal so a circle with no
    # signals yet is considered "open" (someone has to signal first).
    window_closes_at: Optional[datetime] = None
    # Per-member approval of the current proposal. member_id → approved?.
    # Populated by POST /proposals/{id}/approve (M8). Cleared when a new
    # proposal is set (a re-propose resets the approval slate).
    approvals: Dict[str, bool] = field(default_factory=dict)
    # The pool this circle was matched into (M8). None until /pools/match runs.
    pool_id: Optional[str] = None

    def is_open(self, now: Optional[datetime] = None) -> bool:
        """True if the pooling window is still accepting signals.

        In DEMO_MODE the window never closes, so a demo can be recorded at any
        time of day without the seeded window expiring mid-take.
        """
        from app.config import get_settings

        if get_settings().demo_mode:
            return True
        if self.window_closes_at is None:
            return True
        now = now or _now()
        return now < self.window_closes_at

    def signal_by(self, member_id: str) -> Optional[SignalAck]:
        for sig in self.signals:
            if sig.member_id == member_id:
                return sig
        return None


class MemoryStore:
    """Single-process store. One instance per app, accessed via ``get_store``."""

    def __init__(self) -> None:
        self._circles: Dict[str, CircleRecord] = {}
        self._lock = threading.Lock()

    # -- circles ----------------------------------------------------------

    def create_circle(self, body: CircleCreate) -> CircleRecord:
        """Create a new circle and return the record. ID is generated."""
        rec = CircleRecord(
            circle_id=_new_id("c"),
            name=body.name,
            hostel=body.hostel,
            floor=body.floor,
            window_minutes=body.window_minutes,
        )
        with self._lock:
            self._circles[rec.circle_id] = rec
        return rec

    def get_circle(self, circle_id: str) -> Optional[CircleRecord]:
        with self._lock:
            return self._circles.get(circle_id)

    def list_circles(self) -> List[CircleRecord]:
        with self._lock:
            return list(self._circles.values())

    # -- signals ----------------------------------------------------------

    def add_signal(self, circle_id: str, ack: SignalAck) -> CircleRecord:
        """Record a member's signal. Idempotent per member — re-signaling updates.

        On the first signal, the pooling window opens and ``window_closes_at``
        is set to ``now + window_minutes``.
        """
        with self._lock:
            rec = self._circles.get(circle_id)
            if rec is None:
                raise KeyError(circle_id)
            # Replace any prior signal from the same member (idempotent update)
            rec.signals = [s for s in rec.signals if s.member_id != ack.member_id]
            rec.signals.append(ack)
            # Open the window on first signal if not already open
            if rec.window_closes_at is None:
                rec.window_closes_at = ack.signal_at + timedelta(minutes=rec.window_minutes)
            return rec

    # -- members ----------------------------------------------------------

    def add_member(self, circle_id: str, member: MemberRef) -> CircleRecord:
        with self._lock:
            rec = self._circles.get(circle_id)
            if rec is None:
                raise KeyError(circle_id)
            # idempotent — adding the same member twice is a no-op
            if not any(m.member_id == member.member_id for m in rec.members):
                rec.members.append(member)
            return rec

    # -- proposals --------------------------------------------------------

    def set_proposal(self, circle_id: str, proposal: "Proposal") -> None:
        """Persist the latest generated proposal on the circle (M6).

        Also clears any prior approvals — a re-propose resets the approval
        slate so members must re-approve the new cart.
        """
        with self._lock:
            rec = self._circles.get(circle_id)
            if rec is None:
                raise KeyError(circle_id)
            rec.proposal = proposal
            rec.approvals = {}

    def get_proposal(self, circle_id: str) -> Optional["Proposal"]:
        with self._lock:
            rec = self._circles.get(circle_id)
            return rec.proposal if rec else None

    def find_circle_by_proposal(self, proposal_id: str) -> Optional[CircleRecord]:
        """Reverse lookup: find the circle that owns ``proposal_id``.

        Used by POST /proposals/{proposal_id}/approve, where the caller
        knows the proposal id but not the circle id.
        """
        with self._lock:
            for rec in self._circles.values():
                if rec.proposal is not None and rec.proposal.proposal_id == proposal_id:
                    return rec
            return None

    # -- approvals (M8) ---------------------------------------------------

    def set_approval(self, circle_id: str, member_id: str, approved: bool) -> Dict[str, bool]:
        """Record a member's approval (or rejection) of the circle's proposal.

        Returns the full approval map for the circle (member_id → approved?).
        Only members who have responded appear in the map.
        """
        with self._lock:
            rec = self._circles.get(circle_id)
            if rec is None:
                raise KeyError(circle_id)
            rec.approvals[member_id] = approved
            return dict(rec.approvals)

    def get_approvals(self, circle_id: str) -> Dict[str, bool]:
        with self._lock:
            rec = self._circles.get(circle_id)
            return dict(rec.approvals) if rec else {}

    # -- pools (M8) -------------------------------------------------------

    def set_pool_id(self, circle_id: str, pool_id: str) -> None:
        """Tag a circle with the pool it was matched into."""
        with self._lock:
            rec = self._circles.get(circle_id)
            if rec is None:
                raise KeyError(circle_id)
            rec.pool_id = pool_id

    def get_pool_id(self, circle_id: str) -> Optional[str]:
        with self._lock:
            rec = self._circles.get(circle_id)
            return rec.pool_id if rec else None

    def find_circles_by_pool(self, pool_id: str) -> List[CircleRecord]:
        """Reverse lookup: every circle tagged with ``pool_id``.

        Returns circles in insertion order (the anchor — the circle that
        called /pools/match — is not specially marked, but in practice the
        anchor is created first). Used by POST /orders/{pool_id}/place to
        resolve the pool's anchor circle for the cart + gate point.
        """
        with self._lock:
            return [rec for rec in self._circles.values() if rec.pool_id == pool_id]

    def find_anchor_for_pool(self, pool_id: str) -> Optional[CircleRecord]:
        """The circle whose proposal drives a pooled order.

        The anchor is the pool member with a non-empty proposal — i.e. the
        circle that ran /pools/match (it must have had a proposal to match
        on). Falls back to the first pool member if none have a proposal.
        """
        members = self.find_circles_by_pool(pool_id)
        if not members:
            return None
        for rec in members:
            if rec.proposal is not None:
                return rec
        return members[0]

    # -- demo mode --------------------------------------------------------

    def seed_demo_circle(self, rec: CircleRecord) -> None:
        """Drop in a pre-built circle record (DEMO_MODE boot). Overwrites by id."""
        with self._lock:
            self._circles[rec.circle_id] = rec

    def reset(self) -> None:
        """Clear everything. Used by tests for isolation."""
        with self._lock:
            self._circles.clear()


# --------------------------------------------------------------------------
# Module-level singleton
# --------------------------------------------------------------------------

_store: Optional[MemoryStore] = None
_store_lock = threading.Lock()


def get_store() -> MemoryStore:
    """Return the process-wide store. Created once on first access."""
    global _store
    if _store is None:
        with _store_lock:
            if _store is None:
                _store = MemoryStore()
    return _store
