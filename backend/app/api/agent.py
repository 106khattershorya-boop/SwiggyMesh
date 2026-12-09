"""Agent routes — the conversational layer over the deterministic core.

M7: ``POST /circles/{circle_id}/agent`` runs one turn of the LangGraph agent.
The agent walks the 7-step journey (intake → retrieve → optimise → cart →
pool → place → cross-sell) and returns the assistant's reply plus the
current step. The client calls this endpoint repeatedly, passing the prior
history each turn, until ``step == 'done'``.

The agent uses the LLM only for the conversational surface (extracting
preferences, phrasing replies). The deterministic work — constraint
solving, cart building, order placement — is done by the existing services,
called as tools. Set ``LLM_MODE=stub`` for offline/deterministic runs.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, status

from app.agent import run_agent_turn
from app.api.errors import ContractError, bad_request, not_found
from app.models.schemas import AgentTurnIn, AgentTurnOut, Proposal
from app.store.memory import MemoryStore, get_store

router = APIRouter()


@router.post(
    "/circles/{circle_id}/agent",
    response_model=AgentTurnOut,
    status_code=status.HTTP_200_OK,
)
async def agent_turn(
    circle_id: str,
    body: AgentTurnIn,
    store: MemoryStore = Depends(get_store),
) -> AgentTurnOut:
    """Run one conversational turn of the campus-ordering agent.

    The agent picks up where the last turn left off (using ``body.history``)
    and runs as far as it can: it stops when it needs more info from the
    member (``pending_question`` set), when the journey is complete
    (``step == 'done'``), or on a non-fatal error.
    """
    circle = store.get_circle(circle_id)
    if circle is None:
        raise not_found("circle", circle_id)

    if not body.message:
        raise bad_request("empty_message", "The agent needs a message to act on.")

    prior = [{"role": m.role, "content": m.content} for m in body.history]

    # Map the string resume_step to the enum (None → fresh turn at intake).
    from app.agent.state import AgentStep
    resume_step = None
    if body.resume_step:
        try:
            resume_step = AgentStep(body.resume_step)
        except ValueError:
            raise bad_request(
                "bad_resume_step",
                f"resume_step must be one of: {', '.join(s.value for s in AgentStep)}",
            )

    try:
        state = await run_agent_turn(
            circle_id=circle_id,
            member_id=body.member_id,
            user_message=body.message,
            prior_messages=prior,
            resume_step=resume_step,
        )
    except ContractError:
        # ContractErrors (not_found, bad_request, …) already carry the right
        # status code and the uniform envelope — re-raise untouched.
        raise
    except Exception as e:
        # Genuinely unexpected failures → 400 with the envelope. The journey
        # can usually be retried with a rephrase, and a 500 would break the
        # chat UI's retry flow.
        raise bad_request("agent_failed", str(e))

    # Build the outgoing history: prior + this user turn + the assistant reply.
    history = list(prior)
    history.append({"role": "user", "content": body.message})
    if state.get("reply"):
        history.append({"role": "assistant", "content": state["reply"]})

    proposal = state.get("proposal")
    return AgentTurnOut(
        circle_id=circle_id,
        member_id=body.member_id,
        reply=state.get("reply") or "",
        step=state.get("step", "done").value if hasattr(state.get("step"), "value") else str(state.get("step", "done")),
        pending_question=state.get("pending_question"),
        proposal=proposal if isinstance(proposal, Proposal) else None,
        order_id=state.get("order_id"),
        error=state.get("error"),
        history=history,
    )
