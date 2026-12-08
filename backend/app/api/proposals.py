"""Proposal routes — propose (run the agent) and approve.

M4: still stubs. Real logic lands in M7 (LangGraph agent) for propose and
M8 (pooling/approve) for approve.
"""
from __future__ import annotations

from fastapi import APIRouter

from app.api.errors import raise_not_implemented
from app.models.schemas import ApproveAck, ApproveIn, Proposal

router = APIRouter()


@router.post("/circles/{circle_id}/propose", response_model=Proposal)
def propose(circle_id: str) -> Proposal:
    """Run the agent on all preferences → one proposal."""
    raise raise_not_implemented("proposals_propose")


@router.post("/proposals/{proposal_id}/approve", response_model=ApproveAck)
def approve(proposal_id: str, body: ApproveIn) -> ApproveAck:
    """A member approves their share."""
    raise raise_not_implemented("proposals_approve")
