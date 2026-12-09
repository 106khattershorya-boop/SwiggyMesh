"""Pool matching route.

M8: real matcher. ``POST /pools/match`` takes an anchor circle + its
proposal and finds every other circle in the same hostel whose pooling
window still overlaps, combining them into one Pool (one rider, one gate
hand-off, multiple drops). Each matched circle is tagged with the pool_id
in the store so the place step can find them.

See ``app.services.pooling`` for the matching logic.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, status

from app.api.errors import bad_request, not_found
from app.models.schemas import Pool, PoolMatchIn, ProposalStatus
from app.services.pooling import PoolMatcher
from app.store.memory import MemoryStore, get_store

router = APIRouter()


def _matcher(store: MemoryStore = Depends(get_store)) -> PoolMatcher:
    """Build a matcher bound to this request's store (tests swap the store)."""
    return PoolMatcher(store)


@router.post("/pools/match", response_model=Pool, status_code=status.HTTP_200_OK)
def match_pool(body: PoolMatchIn, matcher: PoolMatcher = Depends(_matcher)) -> Pool:
    """Match the anchor circle with other circles in the same hostel window.

    The anchor must have a proposal with status ``pending`` (a fit was
    found). Circles without an approved proposal still join the pool — they
    contribute ₹0 to the total until their cart is finalised.
    """
    store: MemoryStore = get_store()
    circle = store.get_circle(body.circle_id)
    if circle is None:
        raise not_found("circle", body.circle_id)

    proposal = store.get_proposal(body.circle_id)
    if proposal is None:
        raise bad_request(
            "no_proposal",
            "Generate a proposal for this circle before matching a pool.",
        )
    if proposal.status == ProposalStatus.NO_FIT:
        raise bad_request(
            "no_fit",
            "This circle's proposal has no fit — can't pool an empty cart.",
        )

    return matcher.match(body.circle_id, body.proposal_id, body.window_minutes)
