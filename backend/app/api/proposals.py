"""Proposal routes — propose (run the generator) and approve.

M6: ``propose`` is now real — runs the deterministic constraint solver
(``app.services.proposal_generator``) over the circle's collected signals
and the MCP client's restaurant/menu data. Returns one pooled Proposal.

M7 will swap the generator for a LangGraph agent that calls the same
constraint logic as a tool (the generator stays as the deterministic core).
``approve`` remains a stub until M8 (pooling/approve).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, status

from app.api.errors import not_found, raise_not_implemented
from app.models.schemas import ApproveAck, ApproveIn, Proposal
from app.services.proposal_generator import ProposalGenerator, get_generator
from app.store.memory import MemoryStore, get_store

router = APIRouter()


@router.post("/circles/{circle_id}/propose", response_model=Proposal, status_code=status.HTTP_200_OK)
async def propose(
    circle_id: str,
    store: MemoryStore = Depends(get_store),
    gen: ProposalGenerator = Depends(get_generator),
) -> Proposal:
    """Run the proposal generator on the circle's collected signals → one
    pooled proposal (status ``pending``) or ``no_fit`` if no restaurant
    satisfies everyone's diet/time/budget constraints."""
    circle = store.get_circle(circle_id)
    if circle is None:
        raise not_found("circle", circle_id)
    proposal = await gen.generate(circle)
    # Persist the proposal on the circle so /status and /approve can find it.
    store.set_proposal(circle_id, proposal)
    return proposal


@router.post("/proposals/{proposal_id}/approve", response_model=ApproveAck)
def approve(proposal_id: str, body: ApproveIn) -> ApproveAck:
    """A member approves their share. Lands in M8 (pooling/approve)."""
    raise raise_not_implemented("proposals_approve")
