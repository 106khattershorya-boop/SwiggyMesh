"""The LangGraph state machine for the campus-ordering agent.

Graph topology::

    START → intake → retrieve → optimise → cart → place → cross_sell → END
                ↑        |          |        ↑
                └─needs─┘          └─rejected─┘
                 info               (edit loop)

Each node is an async function (AgentState) → dict[partial state]. LangGraph
merges the returned dict into the running state. Routing between nodes is
done with conditional edges that inspect the state (e.g. ``intake`` →
``retrieve`` only once the prefs are complete; otherwise back to the user).

Deterministic vs LLM:
    - intake:        LLM extracts {diet, budget, time, craving} from free text
    - retrieve:      pure — loads candidate restaurants via mcp_client
    - optimise:      pure — runs proposal_generator (the M6 constraint solver)
    - cart:          LLM phrases the proposal; reads user approve/edit intent
    - place:         pure — calls the orders place/track logic
    - cross_sell:    LLM drafts a one-line Instamart suggestion (M10 stubs the
                     actual product lookup)
    - done:          terminal

The graph is built once (module-level ``_AGENT``) and invoked per turn with
a fresh state. Conversation continuity across turns comes from the
``messages`` list the caller passes back in.
"""
from __future__ import annotations

import json
from typing import Any, Dict, Optional

from langgraph.graph import END, START, StateGraph

from app.agent.state import AgentState, AgentStep, Message, initial_state
from app.models.schemas import (
    Diet,
    Proposal,
    ProposalStatus,
    SignalAck,
    SignalIn,
)
from app.services.proposal_generator import ProposalGenerator
from app.store.memory import MemoryStore, get_store
from app.tools.llm_client import LLMClient, get_llm_client
from app.tools.mcp_client import SwiggyMCPClient, SwiggyMCPError, get_mcp_client
from datetime import datetime, timezone


# --------------------------------------------------------------------------
# Helpers shared across nodes
# --------------------------------------------------------------------------

def _push_message(state: AgentState, role: str, content: str) -> None:
    """Append a message to the conversation history (mutates the list in place)."""
    state["messages"].append({"role": role, "content": content})


def _store() -> MemoryStore:
    return get_store()


def _mcp() -> SwiggyMCPClient:
    return get_mcp_client()


def _llm() -> LLMClient:
    return get_llm_client()


# --------------------------------------------------------------------------
# Node 1 — INTAKE
# --------------------------------------------------------------------------

_INTAKE_SYSTEM = (
    "You are the intake node of a campus food-ordering agent. "
    "Extract the member's dietary preference, budget (rupees, integer), "
    "time limit (minutes from now, integer) and craving (a food word or null) "
    "from the conversation. If they give a clock time, convert it to minutes "
    "from the reference time given below. "
    "Reply with ONLY a JSON object: "
    '{"diet": "veg|non_veg|eggetarian|jain", "budget": int, '
    '"time_limit_min": int, "craving": str|null}. '
    "Omit any field the member has not given. Do not invent values."
)


def _user_texts(state: AgentState) -> list:
    return [m["content"] for m in state.get("messages", []) if m.get("role") == "user" and m.get("content")]


async def intake_node(state: AgentState) -> Dict[str, Any]:
    """Extract structured preferences from the member's free-text message.

    Numbers and diet come from deterministic rules (``agent.parse``) over the
    whole conversation so far; the LLM only fills gaps (e.g. a craving) and its
    numbers are sanity-checked. Fields the member already signalled earlier
    are reused. If something is still missing, ask for exactly that.
    """
    user_msg = state.get("user_message", "")
    if not user_msg:
        return {"step": AgentStep.INTAKE, "reply": "What would you like to order tonight?"}

    from app.agent.parse import parse_preferences, sane

    circle = _store().get_circle(state["circle_id"])
    ref = getattr(circle, "created_at", None) if circle else None
    if ref is None or not hasattr(ref, "replace"):
        ref = datetime.now(timezone.utc)
    texts = _user_texts(state) or [user_msg]
    rules = parse_preferences(texts, ref)

    llm_prefs: dict = {}
    if not (rules.get("diet") and rules.get("budget") and rules.get("time_limit_min")):
        try:
            convo = "\n".join(f"Member: {t}" for t in texts)
            prompt = f"Reference time (now): {ref.strftime('%H:%M')}\n{convo}"
            llm_prefs = sane(_llm().chat_json(prompt, system=_INTAKE_SYSTEM) or {})
            if llm_prefs.get("diet") not in ("veg", "non_veg", "eggetarian", "jain"):
                llm_prefs.pop("diet", None)
        except Exception as e:  # noqa: BLE001 — rules alone can still complete the turn
            state["error"] = f"LLM extraction failed ({e}); used rules only."

    # Earlier signal of this member (so "under 120" alone just updates budget).
    prior = {}
    if circle:
        for sg in circle.signals:
            if sg.member_id == state["member_id"]:
                prior = {"diet": sg.diet.value, "budget": sg.budget,
                         "time_limit_min": sg.time_limit_min, "craving": sg.craving}
    # Precedence: explicit rules > LLM > earlier signal.
    prefs = {**{k: v for k, v in prior.items() if v is not None},
             **llm_prefs, **rules}
    prefs["confidence"] = "high"

    diet = prefs.get("diet")
    budget = prefs.get("budget")
    time_limit = prefs.get("time_limit_min")
    craving = prefs.get("craving")
    confidence = prefs.get("confidence", "low")

    # Validate diet against the enum
    if diet and diet.upper() in Diet.__members__:
        diet_enum = Diet[diet.upper()]
    else:
        diet_enum = None

    missing = []
    if diet_enum is None:
        missing.append("diet (veg/non_veg/eggetarian/jain)")
    if budget is None or budget <= 0:
        missing.append("budget")
    if time_limit is None or time_limit <= 0:
        missing.append("time limit")

    if missing:
        have = []
        if diet_enum is not None:
            have.append(diet_enum.value)
        if budget:
            have.append(f"₹{budget}")
        if time_limit:
            have.append(f"{time_limit} min")
        question = (
            (f"Got {', '.join(have)}. " if have else "")
            + f"I still need your {' and '.join(missing)} — "
            + "for example: \"veg, under ₹150, within 40 min\"."
        )
        _push_message(state, "assistant", question)
        return {
            "step": AgentStep.INTAKE,
            "diet": diet,
            "budget": budget,
            "time_limit_min": time_limit,
            "craving": craving,
            "pending_question": question,
            "reply": question,
        }

    # Complete prefs — commit the signal to the store AND auto-register the
    # member on the circle (mirrors what the /circles/{id}/signal route does,
    # so the proposal generator sees a non-empty members list).
    signal = SignalAck(
        circle_id=state["circle_id"],
        member_id=state["member_id"],
        budget=budget,
        diet=diet_enum,
        time_limit_min=time_limit,
        craving=craving,
        signal_at=datetime.now(timezone.utc),
    )
    store = _store()
    from app.models.schemas import MemberRef
    store.add_member(state["circle_id"], MemberRef(
        member_id=state["member_id"], name=state["member_id"],
    ))
    store.add_signal(state["circle_id"], signal)

    ack_msg = (
        f"Got it — {diet_enum.value}, budget ₹{budget}, need it in {time_limit} min"
        + (f", craving {craving}." if craving else ".")
        + " Let me find a restaurant."
    )
    _push_message(state, "assistant", ack_msg)
    return {
        "step": AgentStep.RETRIEVE,
        "diet": diet_enum.value,
        "budget": budget,
        "time_limit_min": time_limit,
        "craving": craving,
        "signal": signal,
        "pending_question": None,
        "reply": ack_msg,
    }


def _heuristic_extract(text: str) -> dict:
    """Keyword-based fallback when the LLM is unavailable.

    Catches common cases ('veg', '₹150', '30 min', 'paratha') so the demo
    works even in pure stub mode.
    """
    import re
    t = text.lower()
    diet = None
    for d in ("veg", "non_veg", "non-veg", "eggetarian", "jain"):
        if d in t:
            diet = "non_veg" if d in ("non_veg", "non-veg") else d
            break
    budget = None
    m = re.search(r"₹?\s*(\d{2,4})", text)
    if m:
        budget = int(m.group(1))
    time_limit = None
    m = re.search(r"(\d{1,3})\s*(?:min|minutes|m\b)", t)
    if m:
        time_limit = int(m.group(1))
    craving = None
    for word in ("paratha", "pizza", "momo", "biryani", "dosa", "burger", "idli"):
        if word in t:
            craving = word
            break
    return {
        "diet": diet, "budget": budget, "time_limit_min": time_limit,
        "craving": craving, "confidence": "high" if diet and budget else "low",
    }


# --------------------------------------------------------------------------
# Node 2 — RETRIEVE
# --------------------------------------------------------------------------

async def retrieve_node(state: AgentState) -> Dict[str, Any]:
    """Load candidate restaurants + menus via the MCP client.

    Pure deterministic step — no LLM. We fetch the restaurant list so the
    optimise node has data to score. In seed mode this reads local JSON;
    in live mode it calls Swiggy. The list itself isn't returned to the user
    (the optimise node picks the winner), so no message is pushed.
    """
    # The proposal_generator loads candidates itself; we just confirm the
    # MCP client is reachable and advance. This node exists as a distinct
    # step so the graph topology matches the README's 7-step narrative and
    # so M8 (pooling) can fan out here.
    try:
        addrs = await _mcp().get_addresses()
        addr_id = addrs.get("resolution", {}).get("defaultAddressId", "")
        search = await _mcp().search_restaurants(addr_id, state.get("craving") or "")
        state["_restaurant_count"] = len(search.get("restaurants", []))
    except SwiggyMCPError as e:
        state["error"] = f"retrieve: {e}"

    return {"step": AgentStep.OPTIMISE}


# --------------------------------------------------------------------------
# Node 3 — OPTIMISE
# --------------------------------------------------------------------------

async def optimise_node(state: AgentState) -> Dict[str, Any]:
    """Run the M6 constraint solver → produce a Proposal.

    Pure deterministic step — calls proposal_generator on the circle's
    collected signals. If the solver returns ``no_fit``, the graph surfaces
    that and ends; otherwise advances to CART.
    """
    circle = _store().get_circle(state["circle_id"])
    if circle is None or not circle.signals:
        msg = "No signals yet — I can't optimise an empty circle."
        _push_message(state, "assistant", msg)
        return {"step": AgentStep.DONE, "reply": msg}

    gen = ProposalGenerator(_mcp())
    proposal: Proposal = await gen.generate(circle)
    _store().set_proposal(state["circle_id"], proposal)

    if proposal.status == ProposalStatus.NO_FIT:
        reason = proposal.why_fits[0].reason if proposal.why_fits else "no fit"
        msg = f"Sorry — I couldn't find a restaurant that works for everyone. {reason}"
        if state.get("reply"):
            msg = f"{state['reply']}\n\n{msg}"
        _push_message(state, "assistant", msg)
        return {
            "step": AgentStep.DONE,
            "proposal": proposal,
            "reply": msg,
        }

    return {
        "step": AgentStep.CART,
        "proposal": proposal,
    }


# --------------------------------------------------------------------------
# Node 4 — CART
# --------------------------------------------------------------------------

_CART_SYSTEM = (
    "You are the cart node of a campus food-ordering agent. "
    "You are given a pooled Proposal (restaurant, items, per-member shares, "
    "why-fits reasons). Write a short, friendly message (2-3 sentences) "
    "presenting it to the member. Mention the restaurant, the total, their "
    "share, and that they can reply 'approve' or 'edit'. "
    "Do not invent numbers — use only what's in the proposal."
)


async def cart_node(state: AgentState) -> Dict[str, Any]:
    """Present the proposal and read the member's approve/edit intent.

    First visit (arriving from optimise): present the proposal via the LLM
    and ask for approval. The user_message at this point is the *intake*
    message (e.g. "veg, ₹200, 45min") — NOT an approve/edit intent — so we
    ignore it on first visit and present.

    Resume visit (the client passed step=cart + a new user_message): treat
    the message as approve/edit intent. 'approve' → POOL; anything else →
    stay in CART and ask what to change.
    """
    proposal: Optional[Proposal] = state.get("proposal")
    if proposal is None:
        return {"step": AgentStep.DONE, "reply": "No proposal to present."}

    # Did we arrive here fresh from optimise, or is this a resume? We detect
    # a resume by checking whether the proposal was already presented (i.e.
    # a pending_question from a prior cart visit exists in the history).
    # Simpler: the client sets a `resuming` flag when it passes step=cart.
    resuming = state.get("resuming", False)
    user_msg = (state.get("user_message") or "").lower().strip()

    if resuming and user_msg:
        if user_msg in ("approve", "approved", "yes", "confirm", "ok", "lgtm", "place", "order"):
            ack = "Great — placing the order now."
            _push_message(state, "assistant", ack)
            return {"step": AgentStep.POOL, "approved": True, "reply": ack}
        if user_msg in ("edit", "change", "no", "different"):
            q = "What would you like to change — the restaurant, the items, or your share?"
            _push_message(state, "assistant", q)
            return {"step": AgentStep.CART, "pending_question": q, "reply": q}
        # Any other message in the cart step is treated as an edit request.
        q = "Got it. What would you like to change about the order?"
        _push_message(state, "assistant", q)
        return {"step": AgentStep.CART, "pending_question": q, "reply": q}

    # First visit (fresh from optimise) — present the proposal.
    proposal_brief = _proposal_brief(proposal, state["member_id"])
    try:
        phrased = _llm().chat(proposal_brief, system=_CART_SYSTEM).content
    except Exception:
        phrased = _fallback_present(proposal, state["member_id"])

    _push_message(state, "assistant", phrased)
    return {
        "step": AgentStep.CART,
        "pending_question": phrased,
        "reply": phrased,
    }


def _proposal_brief(p: Proposal, member_id: str) -> str:
    """Serialize the proposal into a compact text brief for the LLM."""
    lines = [f"Restaurant: {p.restaurant}", f"Total: ₹{p.total}", "Items:"]
    for it in p.items:
        who = ", ".join(it.assigned_to) if it.assigned_to else "shared"
        lines.append(f"  - {it.name} x{it.quantity} @ ₹{it.price} (for: {who})")
    my_share = next((s for s in p.share_per_member if s.member_id == member_id), None)
    if my_share:
        lines.append(f"Your share: ₹{my_share.share} ({', '.join(my_share.items)})")
    if p.why_fits:
        lines.append("Why it fits: " + " · ".join(w.reason for w in p.why_fits))
    return "\n".join(lines)


def _fallback_present(p: Proposal, member_id: str) -> str:
    """Deterministic presentation if the LLM is unavailable."""
    my_share = next((s for s in p.share_per_member if s.member_id == member_id), None)
    share_txt = f"Your share is ₹{my_share.share}." if my_share else ""
    return (
        f"I found {p.restaurant} for the group — total ₹{p.total}, {share_txt} "
        f"Reply 'approve' to confirm or 'edit' to change something."
    )


# --------------------------------------------------------------------------
# Node 5 — POOL (M8: real matcher)
# --------------------------------------------------------------------------

async def pool_node(state: AgentState) -> Dict[str, Any]:
    """Match this circle's order with other circles in the same hostel window.

    M8: real matcher. Calls the pooling service to combine this circle with
    every other open circle in the same hostel into one Pool (one rider,
    one gate hand-off). The pool_id is stored on the circle so the place
    node can find it. Even a solo circle becomes a "pool of one" — that's
    a valid (if zero-savings) trip.
    """
    from app.services.pooling import PoolMatcher
    circle_id = state["circle_id"]
    proposal = state.get("proposal") or _store().get_proposal(circle_id)
    if proposal is None:
        # No proposal to pool — skip straight to place (the place node will
        # surface its own error if there's nothing to place).
        return {"step": AgentStep.PLACE}

    matcher = PoolMatcher(_store())
    try:
        pool = matcher.match(circle_id, proposal.proposal_id)
    except KeyError:
        pool = None

    if pool is not None and pool.trips_saved > 0:
        msg = (
            f"Pooled with {pool.member_count} others from your hostel — "
            f"{pool.trips_saved} trip{'s' if pool.trips_saved != 1 else ''} saved, "
            f"one rider to {pool.gate_point}."
        )
        _push_message(state, "assistant", msg)
        return {"step": AgentStep.PLACE, "reply": msg}

    # Solo pool (no other open circles in the hostel) — no message, just proceed.
    return {"step": AgentStep.PLACE}


# --------------------------------------------------------------------------
# Node 6 — PLACE & TRACK
# --------------------------------------------------------------------------

async def place_node(state: AgentState) -> Dict[str, Any]:
    """Place the order via the MCP client and fetch the initial timeline.

    Builds the cart from the proposal first (the seed MCP client requires a
    cart before place_food_order), then places. Reuses the same mcp_client
    the /orders routes use, so behaviour is identical whether the order
    comes from the REST endpoint or the agent.
    """
    circle_id = state["circle_id"]
    mcp = _mcp()
    proposal: Optional[Proposal] = state.get("proposal") or _store().get_proposal(circle_id)
    if proposal is None or proposal.status != ProposalStatus.PENDING:
        msg = "No approved proposal to place. Generate and approve one first."
        _push_message(state, "assistant", msg)
        return {"step": AgentStep.DONE, "reply": msg, "error": msg}

    try:
        addrs = await mcp.get_addresses()
        addr_id = addrs["resolution"]["defaultAddressId"]
    except (KeyError, SwiggyMCPError) as e:
        msg = f"I couldn't resolve a delivery address ({e})."
        _push_message(state, "assistant", msg)
        return {"step": AgentStep.DONE, "reply": msg, "error": str(e)}

    # Build the cart from the proposal. We need menu_item_ids, which the
    # proposal doesn't carry — look up the restaurant's menu and match by
    # name + price. This is a prototype convenience; a production agent
    # would carry item_ids through the whole flow.
    try:
        menu_resp = await mcp.get_restaurant_menu(addr_id, proposal.restaurant_id)
        id_by_name_price = {}
        for cat in menu_resp.get("categories", []):
            for it in cat.get("items", []):
                id_by_name_price[(it["name"], int(it["price"]))] = it["id"]
        cart_items = []
        for it in proposal.items:
            mid = id_by_name_price.get((it.name, it.price))
            if mid:
                cart_items.append({"menu_item_id": mid, "quantity": it.quantity})
        if not cart_items:
            raise SwiggyMCPError("Couldn't map proposal items to menu items.")
        await mcp.update_food_cart(
            addr_id, proposal.restaurant_id, proposal.restaurant, cart_items
        )
    except SwiggyMCPError as e:
        msg = f"Building the cart failed ({e})."
        _push_message(state, "assistant", msg)
        return {"step": AgentStep.DONE, "reply": msg, "error": str(e)}

    try:
        result = await mcp.place_food_order(addr_id, payment_method="Cash")
    except SwiggyMCPError as e:
        msg = f"Placing the order failed ({e})."
        _push_message(state, "assistant", msg)
        return {"step": AgentStep.DONE, "reply": msg, "error": str(e)}

    order_id = result.get("order_id") or result.get("orderId") or ""
    if not order_id:
        msg = "Swiggy returned no order id."
        _push_message(state, "assistant", msg)
        return {"step": AgentStep.DONE, "reply": msg, "error": msg}

    # Fetch the initial tracking timeline (seed mode returns stage=placed).
    try:
        track = await mcp.track_food_order(order_id)
    except SwiggyMCPError:
        track = {}

    eta = _extract_eta(track)
    stage = _extract_stage(track)
    msg = (
        f"Order placed! Order ID {order_id}. "
        f"Status: {stage}. ETA {eta} min. I'll suggest a snack in a moment."
    )
    _push_message(state, "assistant", msg)
    return {
        "step": AgentStep.CROSS_SELL,
        "order_id": order_id,
        "reply": msg,
    }


def _extract_eta(track: dict) -> int:
    orders = track.get("orders") or []
    if orders:
        eta_text = orders[0].get("etaText", "35-45 min")
        import re
        m = re.search(r"\d+", eta_text)
        return int(m.group()) if m else 35
    return 35


def _extract_stage(track: dict) -> str:
    if "current_stage" in track:
        return track["current_stage"]
    orders = track.get("orders") or []
    if orders:
        return (orders[0].get("orderStatus") or "placed").lower()
    return "placed"


# --------------------------------------------------------------------------
# Node 7 — CROSS-SELL (M10 stub)
# --------------------------------------------------------------------------

_CROSS_SELL_SYSTEM = (
    "You are the cross-sell node. The group just placed a food order. "
    "Suggest ONE Instamart add-on (midnight snack, drink, dessert) in a "
    "single short sentence. Be specific but casual. Don't mention prices."
)


async def cross_sell_node(state: AgentState) -> Dict[str, Any]:
    """Suggest the Instamart add-on from the real cross-sell generator (M10).

    Uses ``app.services.suggestions`` to pick a deterministic snack for this
    circle (time-of-day + circle-id), then phrases it as a casual one-liner.
    The Dineout outing card is left for the suggestions endpoint / UI — the
    agent only surfaces the impulse add-on in chat.
    """
    from app.services.suggestions import SuggestionGenerator
    circle_id = state["circle_id"]
    try:
        cards = SuggestionGenerator(_store()).generate(circle_id).cards
        instamart = next((c for c in cards if c.kind == "instamart"), None)
        if instamart is not None:
            suggestion = (
                f"{instamart.title} — ₹{instamart.price}, "
                f"{instamart.subtitle.rstrip('.')}. Want me to add it?"
            )
        else:
            raise RuntimeError("no instamart card")
    except Exception:
        # Fall back to the LLM if the generator fails (e.g. circle gone).
        try:
            suggestion = _llm().chat(
                "The order is placed. Suggest one Instamart add-on.",
                system=_CROSS_SELL_SYSTEM,
            ).content
        except Exception:
            suggestion = "Want to add a cold drink or ice cream from Instamart for the wait?"

    _push_message(state, "assistant", suggestion)
    return {"step": AgentStep.DONE, "reply": suggestion}


# --------------------------------------------------------------------------
# Graph assembly
# --------------------------------------------------------------------------

def build_agent():
    """Compile the LangGraph. Built once; invoked per turn.

    The START edge routes to whichever node ``state['step']`` names, so a
    caller can resume mid-journey (e.g. step=cart to approve a proposal that
    was presented in a prior turn). Fresh turns start at intake.
    """
    g = StateGraph(AgentState)

    g.add_node("intake", intake_node)
    g.add_node("retrieve", retrieve_node)
    g.add_node("optimise", optimise_node)
    g.add_node("cart", cart_node)
    g.add_node("pool", pool_node)
    g.add_node("place", place_node)
    g.add_node("cross_sell", cross_sell_node)

    # START → the node named by state['step'] (default intake via the
    # conditional; if step is unset or unknown, fall back to intake).
    def _start_router(s):
        step = s.get("step")
        if step == AgentStep.CART:
            return "cart"
        if step == AgentStep.PLACE:
            return "place"
        return "intake"

    g.add_conditional_edges(
        START,
        _start_router,
        {"intake": "intake", "cart": "cart", "place": "place"},
    )

    # intake → retrieve once prefs are complete; else it already set a
    # pending_question and returns to the caller (we route to END so the
    # turn ends and the caller can collect the user's answer).
    g.add_conditional_edges(
        "intake",
        lambda s: "retrieve" if s.get("step") == AgentStep.RETRIEVE else END,
        {"retrieve": "retrieve", END: END},
    )

    g.add_edge("retrieve", "optimise")

    # optimise → cart (proposal found) or END (no_fit / error).
    g.add_conditional_edges(
        "optimise",
        lambda s: "cart" if s.get("step") == AgentStep.CART else END,
        {"cart": "cart", END: END},
    )

    # cart → pool (approved) or END (pending question / edit).
    g.add_conditional_edges(
        "cart",
        lambda s: "pool" if s.get("step") == AgentStep.POOL else END,
        {"pool": "pool", END: END},
    )

    g.add_edge("pool", "place")
    g.add_edge("place", "cross_sell")
    g.add_edge("cross_sell", END)

    return g.compile()


# Module-level compiled graph (built once on import).
_AGENT = None


def _get_agent():
    global _AGENT
    if _AGENT is None:
        _AGENT = build_agent()
    return _AGENT


async def run_agent_turn(
    circle_id: str,
    member_id: str,
    user_message: str,
    prior_messages: Optional[list] = None,
    resume_step: Optional[AgentStep] = None,
) -> AgentState:
    """Run one conversational turn of the agent.

    Returns the final state. The HTTP layer reads ``state['reply']`` for the
    assistant's message, ``state['step']`` for how far the journey got, and
    ``state['pending_question']`` to know whether to wait for the user.

    ``prior_messages`` lets the caller pass in conversation history from
    prior turns (so the LLM has context). If None, a fresh history starts.

    ``resume_step`` lets the caller resume mid-journey (e.g. step=cart after
    the user replies 'approve' to a presented proposal). When resuming at
    CART, the proposal is reloaded from the store (it was persisted there by
    the optimise step / the /propose route).
    """
    state = initial_state(circle_id, member_id, user_message, resume_step=resume_step)
    if prior_messages:
        state["messages"] = list(prior_messages) + state["messages"]

    # When resuming at CART, reload the persisted proposal so cart_node has it.
    if resume_step == AgentStep.CART:
        proposal = _store().get_proposal(circle_id)
        if proposal is not None:
            state["proposal"] = proposal

    # Run the graph to completion (or until it hits a pending_question → END).
    result = await _get_agent().ainvoke(state)
    return result
