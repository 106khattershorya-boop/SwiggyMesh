"""Proposal routes — propose (run the generator) and approve.

M6: ``propose`` runs the deterministic constraint solver
(``app.services.proposal_generator``) over the circle's collected signals
and the MCP client's restaurant/menu data. Returns one pooled Proposal.

M7: the LangGraph agent calls the same generator as a tool.

M8: ``approve`` is now real — records each member's approval on the
circle's proposal and returns whether the group is ready to place.
``ready_to_place`` is True once every member who signalled has approved.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, status

from app.api.errors import bad_request, not_found
from app.logging_config import get_logger, metrics
from app.models.schemas import ApproveAck, ApproveIn, Proposal, ProposalStatus
from app.services.proposal_generator import ProposalGenerator, get_generator
from app.store.memory import MemoryStore, get_store

router = APIRouter()
log = get_logger("app.api.proposals")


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
    metrics().inc("proposals_generated")
    log.info(
        "proposal generated",
        extra={
            "circle_id": circle_id,
            "proposal_id": proposal.proposal_id,
            "status": proposal.status,
            "total": proposal.total,
        },
    )
    return proposal


@router.post("/proposals/{proposal_id}/approve", response_model=ApproveAck, status_code=status.HTTP_200_OK)
def approve(proposal_id: str, body: ApproveIn, store: MemoryStore = Depends(get_store)) -> ApproveAck:
    """Record a member's approval (or rejection) of their share.

    Returns the full approval map for the proposal and whether the group is
    ready to place. ``ready_to_place`` is True once every member who
    signalled has approved — at that point the agent (or the /pools/match
    + /orders/place flow) can proceed.
    """
    rec = store.find_circle_by_proposal(proposal_id)
    if rec is None:
        raise not_found("proposal", proposal_id)

    proposal = rec.proposal
    if proposal is None or proposal.status == ProposalStatus.NO_FIT:
        raise bad_request(
            "no_fit",
            "Can't approve a proposal with no fit — regenerate first.",
        )

    # The member must have signalled to approve (no approving for someone
    # who isn't in the group).
    if not any(s.member_id == body.member_id for s in rec.signals):
        raise bad_request(
            "not_in_circle",
            f"Member {body.member_id} hasn't signalled in this circle.",
        )

    approvals = store.set_approval(rec.circle_id, body.member_id, body.approved)

    # Ready to place once every signalled member has approved (and none
    # rejected). A rejection blocks placement — the group must re-propose.
    signalled = {s.member_id for s in rec.signals}
    responded = set(approvals.keys())
    all_approved = all(approvals.get(mid, False) for mid in signalled)
    any_rejected = any(v is False for v in approvals.values())
    ready = signalled.issubset(responded) and all_approved and not any_rejected

    return ApproveAck(
        proposal_id=proposal_id,
        approvals=approvals,
        ready_to_place=ready,
    )
