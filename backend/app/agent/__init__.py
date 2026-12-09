"""LangGraph agent package — the conversational layer over the deterministic core.

M7 wires a 7-step state machine:
    intake → retrieve → optimise → cart → pool → place → cross-sell → done

The LLM (z-ai chat) is only used for the conversational surface: extracting
structured preferences from free text and phrasing replies. The deterministic
work — constraint solving, cart building, order placement — is done by the
existing services (proposal_generator, mcp_client, orders route), called as
tools. The model never invents restaurants, prices, or shares.
"""
from app.agent.state import AgentState, AgentStep, Message, initial_state
from app.agent.graph import build_agent, run_agent_turn

__all__ = ["AgentState", "AgentStep", "Message", "initial_state", "build_agent", "run_agent_turn"]
