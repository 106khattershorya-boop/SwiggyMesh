"""Agent state — the shared dict that flows through the LangGraph nodes.

The state is a TypedDict (LangGraph's convention). Every node reads some
fields and writes some fields; LangGraph merges the returned dict into the
running state by key (additive for lists, overwrite for scalars).

The state carries everything the 7-step journey needs:
    - circle_id + the store-backed circle (members, signals)
    - the member driving this conversation (the "host")
    - the current step the graph is on
    - the running list of conversation turns (user + assistant messages)
    - the proposal produced by the optimise step
    - the placed order + tracking timeline
    - a pending clarifying question (when the agent needs info before
      proceeding)

The LLM is only used to (a) extract structured prefs from free text and
(b) phrase replies. The deterministic logic — constraint solving, cart
building, order placement — happens in the existing services, called as
tools. The LLM never invents restaurants, prices, or shares.
"""
from __future__ import annotations

from enum import Enum
from typing import List, Optional, TypedDict

from app.models.schemas import Proposal, SignalAck, TrackTimeline


class AgentStep(str, Enum):
    """The seven steps of the campus-ordering journey.

    The graph transitions through these in order; each node may short-circuit
    back to the user (e.g. intake → ask a clarifying question → wait) by
    setting ``pending_question`` and returning early.
    """
    INTAKE = "intake"             # collect the member's preferences
    RETRIEVE = "retrieve"         # load candidate restaurants + menus
    OPTIMISE = "optimise"         # run the constraint solver → proposal
    CART = "cart"                 # present + allow edits to the cart
    POOL = "pool"                 # match with other circles (M8)
    PLACE = "place"               # place the order + start tracking
    CROSS_SELL = "cross_sell"     # Instamart suggestion (M10)
    DONE = "done"                 # terminal


class Message(TypedDict):
    """One turn in the conversation. role ∈ {user, assistant}."""
    role: str
    content: str


class AgentState(TypedDict):
    """The state object passed between LangGraph nodes.

    Fields are all optional because the graph starts with only ``circle_id``
    and ``member_id`` and accumulates the rest as it progresses.
    """
    # Identity (set on entry)
    circle_id: str
    member_id: str

    # Current graph step
    step: AgentStep

    # Conversation history (the LLM sees this for context)
    messages: List[Message]

    # The user's latest message (one turn)
    user_message: str

    # Extracted prefs (intake output) — may be partial until clarified
    diet: Optional[str]
    budget: Optional[int]
    time_limit_min: Optional[int]
    craving: Optional[str]

    # The member's signal, once committed to the store
    signal: Optional[SignalAck]

    # The proposal from the optimise step
    proposal: Optional[Proposal]

    # The placed order + tracking timeline
    order_id: Optional[str]
    timeline: Optional[TrackTimeline]

    # When a node needs more info from the user before proceeding, it sets
    # this. The graph returns to the caller with the question; the next
    # invoke carries the answer in user_message and clears this.
    pending_question: Optional[str]

    # The latest assistant reply (what the HTTP layer returns to the client)
    reply: Optional[str]

    # Whether the user approved the proposal in the cart step
    approved: bool

    # Set by the caller when resuming mid-journey (e.g. step=cart). The graph
    # uses this to know a node visit is a "resume" rather than a fresh arrival.
    resuming: bool

    # Error accumulator (non-fatal — the graph surfaces it in the reply)
    error: Optional[str]


def initial_state(
    circle_id: str,
    member_id: str,
    user_message: str,
    resume_step: Optional[AgentStep] = None,
) -> AgentState:
    """Build the entry-point state for a fresh conversation turn.

    ``resume_step`` lets the caller resume the journey mid-graph (e.g. after
    the cart node presented a proposal and the user replied 'approve'). When
    set, the graph starts at that step with ``resuming=True`` instead of
    always restarting at INTAKE.
    """
    start_step = resume_step if resume_step is not None else AgentStep.INTAKE
    return AgentState(
        circle_id=circle_id,
        member_id=member_id,
        step=start_step,
        messages=[{"role": "user", "content": user_message}] if user_message else [],
        user_message=user_message,
        diet=None,
        budget=None,
        time_limit_min=None,
        craving=None,
        signal=None,
        proposal=None,
        order_id=None,
        timeline=None,
        pending_question=None,
        reply=None,
        approved=False,
        resuming=resume_step is not None,
        error=None,
    )
