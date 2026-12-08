"""Proposal routes — propose (run the agent) and approve."""
from __future__ import annotations

from fastapi import APIRouter, status
from fastapi.responses import JSONResponse

from app.models.schemas import ApproveAck, ApproveIn, Proposal

from app.api.circles import _not_implemented

router = APIRouter()


@router.post("/circles/{circle_id}/propose", response_model=Proposal)
def propose(circle_id: str) -> JSONResponse:
    """Run the agent on all preferences → one proposal."""
    return _not_implemented("proposals_propose")


@router.post("/proposals/{proposal_id}/approve", response_model=ApproveAck)
def approve(proposal_id: str, body: ApproveIn) -> JSONResponse:
    """A member approves their share."""
    return _not_implemented("proposals_approve")
