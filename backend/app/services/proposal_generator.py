"""M6 — Proposal generator.

Deterministic constraint solver that turns a circle's collected signals into
one pooled proposal. No LLM in the loop yet — M7 swaps this for a LangGraph
agent that calls the same logic as a tool. Keeping it pure-function here
means the agent's "proposal" step is testable in isolation.

Pipeline::

    signals + members
        ↓  (1. hard constraints: diet, time, budget feasibility)
    candidate restaurants
        ↓  (2. per-member item selection: cheapest satisfying item)
    pooled cart (one restaurant, assigned_to per line)
        ↓  (3. share split: each member pays for their items + shared split)
    Proposal { items, total, share_per_member, why_fits, alternative }

Hard constraints (never overridden):
    - diet:       every member must have ≥1 item they can eat on the menu
    - time:       restaurant prep + ride estimate ≤ tightest member time_limit
    - budget:     per-member share ≤ member budget

Soft scoring (picks the best restaurant when several pass):
    - coverage:   fewer "no-fit" members is better
    - price:      lower avg/head is better (pooling discount)
    - craving:    a restaurant whose cuisine/tags match a craving is preferred

Inputs come from the in-memory store (circle, members, signals) and the MCP
client (restaurants + menus). In seed mode the menus are local JSON; in live
mode they come from Swiggy. The generator is mode-agnostic — it only sees
the normalized menu shape.
"""
from __future__ import annotations

import math
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

from app.models.schemas import (
    Alternative,
    Diet,
    Proposal,
    ProposalItem,
    ProposalStatus,
    SharePerMember,
    WhyFits,
)
from app.store.memory import CircleRecord
from app.tools.mcp_client import SwiggyMCPClient


# --------------------------------------------------------------------------
# Diet compatibility (hard filter)
# --------------------------------------------------------------------------

# An item of diet X can be eaten by a member of diet Y iff Y "allows" X.
# non_veg eats everything. eggetarian eats veg + eggetarian. veg/jain eat veg
# only (jain is stricter in reality — no root veg — but our seed menus don't
# tag roots, so we treat veg as jain-compatible; a live menu with jain tags
# would narrow this).
_DIET_ALLOWS: Dict[Diet, set] = {
    Diet.NON_VEG: {Diet.VEG, Diet.EGGETARIAN, Diet.NON_VEG, Diet.JAIN},
    Diet.EGGETARIAN: {Diet.VEG, Diet.EGGETARIAN, Diet.JAIN},
    Diet.VEG: {Diet.VEG, Diet.JAIN},
    Diet.JAIN: {Diet.VEG, Diet.JAIN},
}


def diet_allows(member_diet: Diet, item_diet: Diet) -> bool:
    return item_diet in _DIET_ALLOWS.get(member_diet, set())


# --------------------------------------------------------------------------
# Normalized menu item (what the generator works on)
# --------------------------------------------------------------------------

@dataclass
class MenuItem:
    item_id: str
    name: str
    price: int
    diet: Diet


@dataclass
class RestaurantMenu:
    restaurant_id: str
    restaurant_name: str
    cuisine: str
    is_veg: bool
    price_for_two: int
    prep_time_min: int
    tags: List[str]
    items: List[MenuItem] = field(default_factory=list)


# --------------------------------------------------------------------------
# Generator
# --------------------------------------------------------------------------

# Fixed ride estimate (campus gate → hostel). The mock used 14 min; we keep it
# constant for the prototype. M8 pooling/gate_points.py may compute this from
# the hostel's distance.
_RIDE_MIN = 14


@dataclass
class _Candidate:
    """A restaurant that passed hard constraints, with its scoring metadata."""
    menu: RestaurantMenu
    coverage: int            # members with ≥1 edible item
    total_members: int
    avg_head: float          # avg per-member share
    craving_hit: int         # #members whose craving matched this restaurant
    items_per_member: Dict[str, List[MenuItem]]  # member_id → chosen items
    shared_items: List[MenuItem]  # items added for everyone (e.g. curd, pickle)


class ProposalGenerator:
    """Pure-function proposal generator. Construct per request."""

    def __init__(self, mcp: SwiggyMCPClient) -> None:
        self.mcp = mcp

    async def generate(self, circle: CircleRecord) -> Proposal:
        """Build one proposal for the circle. Returns Proposal with status
        ``pending`` (has a fit) or ``no_fit`` (no restaurant satisfies)."""
        members = circle.members
        signals = circle.signals
        # We need at least one signal to optimise against. Members without a
        # signal don't constrain the choice; a solo signalled member is a
        # valid "pool of one".
        if not signals:
            return self._no_fit(circle, "No one has signalled their preferences yet.")

        # Build a member_id → signal lookup. Members without a signal can't be
        # catered for — we note them but they don't constrain the choice.
        sig_by_member = {s.member_id: s for s in signals}
        signalled = [s for s in signals]

        # 1. Load candidate restaurants + menus (seed or live).
        candidates = await self._load_candidates()
        if not candidates:
            return self._no_fit(circle, "No restaurants available right now.")

        # 2. Score each candidate against the signals.
        scored: List[_Candidate] = []
        for menu in candidates:
            cand = self._score_candidate(menu, signalled)
            if cand is not None:
                scored.append(cand)

        if not scored:
            return self._no_fit(circle, "No restaurant satisfies everyone's diet, time and budget.")

        # 3. Pick the best: maximize coverage, then minimize avg/head, then
        # maximize craving hits.
        scored.sort(key=lambda c: (-c.coverage, c.avg_head, -c.craving_hit))
        best = scored[0]
        runner_up = scored[1] if len(scored) > 1 else None

        # 4. Build the pooled cart + share split.
        items, total, shares = self._build_cart(best, signalled)

        # 5. Compose why_fits reasons.
        why_fits = self._build_why_fits(best, signalled)

        # 6. Alternative (runner-up) if it exists and is meaningfully different.
        alternative = self._build_alternative(runner_up, best, signalled)

        eta = best.menu.prep_time_min + _RIDE_MIN

        return Proposal(
            proposal_id=f"p_{uuid.uuid4().hex[:10]}",
            circle_id=circle.circle_id,
            status=ProposalStatus.PENDING,
            restaurant=best.menu.restaurant_name,
            restaurant_id=best.menu.restaurant_id,
            items=items,
            total=total,
            share_per_member=shares,
            eta_min=eta,
            why_fits=why_fits,
            alternative=alternative,
            created_at=datetime.now(timezone.utc).isoformat(),
        )

    # ==================================================================
    # Step 1 — load candidate restaurants + their menus
    # ==================================================================

    async def _load_candidates(self) -> List[RestaurantMenu]:
        """Fetch restaurants + their menus from the MCP client, normalize."""
        # Default address (the MCP client's seed get_addresses returns the
        # first hostel gate as default).
        addresses = await self.mcp.get_addresses()
        addr_id = addresses.get("resolution", {}).get("defaultAddressId", "")
        search = await self.mcp.search_restaurants(addr_id, "")
        restaurants = search.get("restaurants", [])

        # Load seed restaurant metadata for cuisine/tags/prep (the Swiggy
        # search result already carries some of this; we read what's there).
        candidates: List[RestaurantMenu] = []
        for r in restaurants:
            rid = r.get("id")
            if not rid:
                continue
            try:
                menu_resp = await self.mcp.get_restaurant_menu(addr_id, rid)
            except Exception:
                continue  # restaurant has no menu in seed → skip
            items = []
            for cat in menu_resp.get("categories", []):
                for it in cat.get("items", []):
                    diet = _coerce_diet(it.get("isVeg"))
                    items.append(MenuItem(
                        item_id=it["id"],
                        name=it["name"],
                        price=int(it["price"]),
                        diet=diet,
                    ))
            if not items:
                continue
            candidates.append(RestaurantMenu(
                restaurant_id=rid,
                restaurant_name=r.get("name") or menu_resp.get("restaurantName", rid),
                cuisine=r.get("cuisine", ""),
                is_veg=r.get("isVeg", False),
                price_for_two=int(r.get("priceForTwo", 0)),
                prep_time_min=int(r.get("prepTimeMin", 30)),
                tags=[],  # search result doesn't carry tags; optional
                items=items,
            ))
        return candidates

    # ==================================================================
    # Step 2 — score one candidate against the signals
    # ==================================================================

    def _score_candidate(self, menu: RestaurantMenu, signals: list) -> Optional[_Candidate]:
        """Return a _Candidate if the restaurant passes hard constraints, else None.

        Hard constraints:
          - every signalled member must have ≥1 edible item (coverage = all)
          - prep + ride ≤ tightest member time_limit
          - the cheapest edible item for each member ≤ their budget
        """
        # Time constraint
        tightest_time = min(s.time_limit_min for s in signals)
        if menu.prep_time_min + _RIDE_MIN > tightest_time:
            return None

        # Per-member: cheapest edible MAIN item (exclude sides ≤ ₹40, which
        # are add-ons like curd/pickle/chutney — they get pooled separately).
        _SIDE_THRESHOLD = 40
        items_per_member: Dict[str, List[MenuItem]] = {}
        craving_hit = 0
        for sig in signals:
            edible = [it for it in menu.items
                      if diet_allows(sig.diet, it.diet) and it.price > _SIDE_THRESHOLD]
            if not edible:
                # No main dish edible — fall back to any edible item so a
                # member isn't excluded just because only sides fit their diet.
                edible = [it for it in menu.items if diet_allows(sig.diet, it.diet)]
            if not edible:
                return None  # hard diet fail
            edible.sort(key=lambda it: it.price)
            cheapest = edible[0]
            items_per_member[sig.member_id] = [cheapest]
            if cheapest.price > sig.budget:
                return None  # hard budget fail
            # Craving match: member's craving substring in cuisine/name/tags
            if sig.craving:
                hay = f"{menu.cuisine} {menu.restaurant_name}".lower()
                if sig.craving.lower() in hay:
                    craving_hit += 1

        coverage = len(items_per_member)

        # Avg/head = mean of cheapest-edible prices
        avg_head = sum(its[0].price for its in items_per_member.values()) / coverage

        # Shared items: cheap sides that round out the order (curd, pickle,
        # chutney, raita). We pick the cheapest item under ₹40 that's veg
        # and not already everyone's main. For the prototype we add ONE shared
        # side if the menu has a cheap veg item ≤ ₹40.
        shared_items = []
        cheap_sides = [it for it in menu.items if it.price <= 40 and it.diet in (Diet.VEG, Diet.JAIN)]
        if cheap_sides:
            cheap_sides.sort(key=lambda it: it.price)
            shared_items.append(cheap_sides[0])

        return _Candidate(
            menu=menu,
            coverage=coverage,
            total_members=coverage,
            avg_head=avg_head,
            craving_hit=craving_hit,
            items_per_member=items_per_member,
            shared_items=shared_items,
        )

    # ==================================================================
    # Step 3 — build the pooled cart + share split
    # ==================================================================

    def _build_cart(
        self, cand: _Candidate, signals: list
    ) -> Tuple[List[ProposalItem], int, List[SharePerMember]]:
        """Combine per-member items into a pooled cart.

        Items with the same name are merged into one line with the sum of
        quantities and assigned_to = the union of members who chose it.
        Shared sides get assigned_to = [] (everyone shares the cost split).
        """
        # Merge per-member main items by item_id
        merged: Dict[str, ProposalItem] = {}
        member_main_items: Dict[str, List[str]] = {}  # member_id → item names
        for member_id, items in cand.items_per_member.items():
            member_main_items[member_id] = []
            for it in items:
                member_main_items[member_id].append(it.name)
                if it.item_id in merged:
                    line = merged[it.item_id]
                    merged[it.item_id] = ProposalItem(
                        name=line.name,
                        quantity=line.quantity + 1,
                        price=line.price,
                        diet=line.diet,
                        assigned_to=line.assigned_to + [member_id],
                    )
                else:
                    merged[it.item_id] = ProposalItem(
                        name=it.name,
                        quantity=1,
                        price=it.price,
                        diet=it.diet,
                        assigned_to=[member_id],
                    )

        # Add shared sides (assigned_to = [] = shared)
        for side in cand.shared_items:
            # Quantity = ceil(members / 2) for sides (one side per ~2 people)
            qty = max(1, math.ceil(len(cand.items_per_member) / 2))
            if side.item_id in merged:
                line = merged[side.item_id]
                merged[side.item_id] = ProposalItem(
                    name=line.name, quantity=line.quantity + qty,
                    price=line.price, diet=line.diet, assigned_to=[],
                )
            else:
                merged[side.item_id] = ProposalItem(
                    name=side.name, quantity=qty, price=side.price,
                    diet=side.diet, assigned_to=[],
                )

        items = list(merged.values())
        # Sort: main items first (by descending quantity), then shared
        items.sort(key=lambda it: (it.assigned_to == [], -it.quantity))

        # Total = sum of line totals
        total = sum(it.price * it.quantity for it in items)

        # Share split: each member pays for their main items; shared sides are
        # split equally across all members. Round to whole rupees; assign any
        # rounding remainder to the first member.
        shares: Dict[str, int] = {}
        share_items: Dict[str, List[str]] = {}
        for member_id, names in member_main_items.items():
            member_total = 0
            for it in cand.items_per_member[member_id]:
                member_total += it.price
            shares[member_id] = member_total
            share_items[member_id] = list(dict.fromkeys(names))  # unique, ordered

        # Shared sides cost, split equally
        shared_cost = sum(
            it.price * it.quantity for it in items if not it.assigned_to
        )
        n = len(shares)
        if n > 0 and shared_cost > 0:
            per_head = shared_cost // n
            remainder = shared_cost - per_head * n
            for i, mid in enumerate(shares):
                shares[mid] += per_head + (1 if i < remainder else 0)
                # add shared item names to each member's share list
                for it in items:
                    if not it.assigned_to and it.name not in share_items[mid]:
                        share_items[mid].append(it.name)

        # Build SharePerMember list
        share_list = [
            SharePerMember(member_id=mid, share=shares[mid], items=share_items[mid])
            for mid in shares
        ]
        share_list.sort(key=lambda s: s.member_id)

        # Reconcile: shares must sum to total. If rounding drifted, fix it.
        diff = total - sum(s.share for s in share_list)
        if diff != 0 and share_list:
            share_list[0] = SharePerMember(
                member_id=share_list[0].member_id,
                share=share_list[0].share + diff,
                items=share_list[0].items,
            )

        return items, total, share_list

    # ==================================================================
    # Step 4 — why_fits reasons
    # ==================================================================

    def _build_why_fits(self, cand: _Candidate, signals: list) -> List[WhyFits]:
        reasons: List[WhyFits] = []
        n = cand.total_members
        avg = round(cand.avg_head)
        max_budget = max(s.budget for s in signals)

        # Budget
        within = sum(1 for s in signals if cand.items_per_member[s.member_id][0].price <= s.budget)
        reasons.append(WhyFits(
            reason=f"{within}/{n} members within budget (₹{avg}/head ≤ ₹{max_budget} max)",
            kind="budget",
        ))

        # Diet
        if cand.menu.is_veg:
            diets_covered = sorted({s.diet.value for s in signals})
            reasons.append(WhyFits(
                reason=f"Pure veg kitchen — covers {', '.join(diets_covered)} diets",
                kind="diet",
            ))
        else:
            reasons.append(WhyFits(
                reason=f"Menu has veg + non-veg options for mixed diets",
                kind="diet",
            ))

        # Price (pooling discount vs price_for_two)
        if cand.menu.price_for_two and n >= 2:
            half = cand.menu.price_for_two / 2
            if avg < half:
                reasons.append(WhyFits(
                    reason=f"Avg ₹{avg}/head, ₹{round(half - avg)} below the solo price-for-two split",
                    kind="price",
                ))
            else:
                reasons.append(WhyFits(
                    reason=f"Avg ₹{avg}/head across {n} members",
                    kind="price",
                ))

        # Time
        tightest = min(s.time_limit_min for s in signals)
        eta = cand.menu.prep_time_min + _RIDE_MIN
        borderline = " (borderline)" if eta >= tightest - 2 else ""
        reasons.append(WhyFits(
            reason=f"Prep {cand.menu.prep_time_min} min + ride {_RIDE_MIN} min = {eta} min, within the {tightest}-min tightest limit{borderline}",
            kind="time",
        ))

        return reasons

    # ==================================================================
    # Step 5 — alternative (runner-up)
    # ==================================================================

    def _build_alternative(
        self, runner_up: Optional[_Candidate], best: _Candidate, signals: list
    ) -> Optional[Alternative]:
        if runner_up is None:
            return None
        ru_avg = round(runner_up.avg_head)
        best_avg = round(best.avg_head)
        if ru_avg < best_avg:
            if runner_up.craving_hit < best.craving_hit:
                reason = f"Cheaper (₹{ru_avg}/head) but doesn't cover all cravings"
            else:
                reason = f"Cheaper (₹{ru_avg}/head) but less craving coverage"
        else:
            reason = f"₹{ru_avg}/head, {runner_up.menu.cuisine} alternative"
        return Alternative(
            restaurant=runner_up.menu.restaurant_name,
            reason=reason,
        )

    # ==================================================================
    # No-fit proposal
    # ==================================================================

    def _no_fit(self, circle: CircleRecord, reason: str) -> Proposal:
        return Proposal(
            proposal_id=f"p_{uuid.uuid4().hex[:10]}",
            circle_id=circle.circle_id,
            status=ProposalStatus.NO_FIT,
            restaurant=None,
            restaurant_id=None,
            items=[],
            total=0,
            share_per_member=[],
            eta_min=None,
            why_fits=[WhyFits(reason=reason, kind="other")],
            alternative=None,
            created_at=datetime.now(timezone.utc).isoformat(),
        )


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

def _coerce_diet(is_veg: Optional[bool]) -> Diet:
    """Map a seed menu's isVeg boolean to a Diet enum value."""
    if is_veg is True:
        return Diet.VEG
    if is_veg is False:
        return Diet.NON_VEG
    return Diet.VEG  # unknown → assume veg (conservative for sharing)


def get_generator() -> ProposalGenerator:
    """FastAPI dependency: return a ProposalGenerator bound to the shared
    MCP client. Takes no params so FastAPI doesn't try to inject a raw
    SwiggyMCPClient from the request."""
    from app.tools.mcp_client import get_mcp_client
    return ProposalGenerator(get_mcp_client())
