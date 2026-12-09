"""Deterministic end-to-end demo runner (M11).

Walks the full campus-ordering journey in-process — no HTTP, no auth — and
prints each step. This is the reproducible "Friday 10pm" path the demo video
follows:

    1. seed two H1 circles (hero + pool partner) via DEMO_MODE seeder
    2. propose on the hero circle          → pooled cart + why-fits
    3. every signalled member approves     → ready_to_place
    4. match the pool                      → trips_saved > 0
    5. build the cart + place              → order_id
    6. track the order                     → 5-stage timeline
    7. cross-sell suggestions              → instamart + dineout cards

Run:  python scripts/run_demo.py
(env: DEMO_MODE=true so the seeder runs; MCP_MODE=seed so no live Swiggy.)
"""
from __future__ import annotations

import asyncio
import os
import sys

# Ensure the backend package is importable when run as a script.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Force the deterministic modes: demo seed + seed MCP (no live Swiggy token).
os.environ.setdefault("DEMO_MODE", "true")
os.environ.setdefault("MCP_MODE", "seed")
os.environ.setdefault("LLM_MODE", "stub")

from app.config import get_settings  # noqa: E402
from app.services.demo_seed import (  # noqa: E402
    DEMO_CIRCLE_ID, DEMO_MEMBERS, seed_if_demo_mode,
)
from app.services.pooling import PoolMatcher  # noqa: E402
from app.services.proposal_generator import ProposalGenerator  # noqa: E402
from app.services.suggestions import SuggestionGenerator  # noqa: E402
from app.store.memory import get_store  # noqa: E402
from app.tools.mcp_client import get_mcp_client  # noqa: E402


def _hr(title: str) -> None:
    print(f"\n{'─' * 60}\n{title}\n{'─' * 60}")


async def run() -> int:
    get_settings.cache_clear()
    store = get_store()
    store.reset()
    from app.tools.mcp_client import reset_seed_state
    reset_seed_state()

    _hr("1. Seed demo circles (DEMO_MODE)")
    seeded = seed_if_demo_mode()
    print(f"seeded: {seeded}")
    hero = store.get_circle(DEMO_CIRCLE_ID)
    print(f"hero circle: {hero.circle_id}  ({hero.name})")
    print(f"  members signalled: {len(hero.signals)}  window open: {hero.is_open()}")
    pool_partner = [c for c in store.list_circles() if c.circle_id != DEMO_CIRCLE_ID][0]
    print(f"pool partner: {pool_partner.circle_id}  ({pool_partner.name})")

    _hr("2. Propose on the hero circle")
    gen = ProposalGenerator(get_mcp_client())
    proposal = await gen.generate(hero)
    store.set_proposal(hero.circle_id, proposal)
    print(f"status: {proposal.status.value}")
    print(f"restaurant: {proposal.restaurant}")
    print(f"total: ₹{proposal.total}  eta: {proposal.eta_min} min")
    print(f"items: {len(proposal.items)}  share per member: {len(proposal.share_per_member)}")
    for wf in proposal.why_fits:
        print(f"  why: {wf.reason}")

    _hr("3. Every signalled member approves")
    for sig in hero.signals:
        store.set_approval(hero.circle_id, sig.member_id, True)
    approvals = store.get_approvals(hero.circle_id)
    print(f"approvals: {len(approvals)}/{len(hero.signals)}  → ready_to_place: {len(approvals) == len(hero.signals)}")

    _hr("4. Match the pool")
    pool = PoolMatcher(store).match(hero.circle_id, proposal.proposal_id)
    print(f"pool_id: {pool.pool_id}")
    print(f"member_count: {pool.member_count}  trips_saved: {pool.trips_saved}")
    print(f"gate_point: {pool.gate_point}  total: ₹{pool.total}")

    _hr("4b. Pool economics (slide 4)")
    from app.services.economics import EconomicsCalculator
    econ = EconomicsCalculator(store).calculate(hero.circle_id)
    print(f"solo cost/head:   ₹{econ.solo_cost_per_head}")
    print(f"pooled cost/head: ₹{econ.pooled_cost_per_head}")
    print(f"saving/head:      ₹{econ.saving_per_head}  ({econ.saving_pct:.0%})")
    print(f"delivery fees saved: ₹{econ.delivery_fees_saved}")
    print(f"CO₂ saved:        {econ.co2_kg_saved} kg")
    print(f"headline: {econ.headline}")

    _hr("5. Build cart + place the order")
    mcp = get_mcp_client()
    addrs = await mcp.get_addresses()
    addr_id = addrs["resolution"]["defaultAddressId"]
    menu = await mcp.get_restaurant_menu(addr_id, proposal.restaurant_id)
    id_by_name_price = {}
    for cat in menu.get("categories", []):
        for it in cat.get("items", []):
            id_by_name_price[(it["name"], int(it["price"]))] = it["id"]
    cart_items = []
    for it in proposal.items:
        mid = id_by_name_price.get((it.name, it.price))
        if mid:
            cart_items.append({"menu_item_id": mid, "quantity": it.quantity})
    await mcp.update_food_cart(addr_id, proposal.restaurant_id, proposal.restaurant, cart_items)
    placed = await mcp.place_food_order(addr_id, payment_method="Cash")
    order_id = placed.get("order_id") or placed.get("orderId")
    print(f"order_id: {order_id}  mode: {mcp.mode_label}")

    _hr("6. Track the order")
    track = await mcp.track_food_order(order_id)
    orders = track.get("orders", [])
    if orders:
        o = orders[0]
        print(f"status: {o.get('orderStatus')}  eta: {o.get('etaText')}")

    _hr("7. Cross-sell suggestions")
    cards = SuggestionGenerator(store).generate(hero.circle_id).cards
    for c in cards:
        price = f"₹{c.price}" if c.price is not None else "reservation"
        print(f"  [{c.kind}] {c.title} — {price}")
        print(f"      {c.subtitle}  (cta: {c.cta})")

    _hr("Demo complete ✅")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
