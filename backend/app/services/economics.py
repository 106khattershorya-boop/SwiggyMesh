"""Pool economics model (M12) — the slide-4 numbers.

Computes what the group pays ordering solo vs pooled:

    solo_cost_per_head    = (food_total + member_count × DELIVERY_FEE) / member_count
    pooled_cost_per_head  = (food_total + 1 × DELIVERY_FEE) / member_count
    saving_per_head       = solo − pooled
    delivery_fees_saved   = trips_saved × DELIVERY_FEE
    co2_kg_saved          = trips_saved × CO2_KG_PER_TRIP

All arithmetic is done in code (never in the head) and rounded so the
numbers are whole-rupee friendly for the slide.

Constants (prototype assumptions, clearly labelled):
    DELIVERY_FEE      = ₹40   — typical Swiggy campus delivery fee
    CO2_KG_PER_TRIP   = 0.5   — a ~3 km two-wheeler delivery ≈ 0.5 kg CO₂
"""
from __future__ import annotations

from app.models.schemas import PoolEconomics
from app.store.memory import MemoryStore

# Prototype assumptions — single source of truth for the economics model.
DELIVERY_FEE = 40  # ₹ per Swiggy delivery trip
CO2_KG_PER_TRIP = 0.5  # kg CO₂ per ~3 km two-wheeler delivery


class EconomicsCalculator:
    """Builds the PoolEconomics for a circle (and its pool, if matched).

    If the circle has been pooled (``pool_id`` set), uses the pool's
    member_count + total. Otherwise treats the circle as a solo order of its
    signalled members (member_count = signalled, trips_saved = 0) so the
    endpoint still returns a meaningful "you'd save X by pooling" number.
    """

    def __init__(self, store: MemoryStore) -> None:
        self.store = store

    def calculate(self, circle_id: str) -> PoolEconomics:
        circle = self.store.get_circle(circle_id)
        if circle is None:
            raise KeyError(circle_id)

        proposal = self.store.get_proposal(circle_id)
        food_total = proposal.total if proposal is not None else 0

        # member_count: signalled members (or members if no signals yet).
        member_count = len(circle.signals) or len(circle.members) or 1
        member_count = max(1, member_count)

        # If this circle was pooled, the pool's member_count + trips_saved
        # reflect the full group; otherwise it's a solo (pool-of-one) view.
        pool_id = circle.pool_id
        if pool_id is not None:
            members = self.store.find_circles_by_pool(pool_id)
            if members:
                member_count = sum(
                    len(c.signals) or len(c.members) for c in members
                )
                member_count = max(1, member_count)
                # Sum food totals across the pool's proposals.
                food_total = sum(
                    (c.proposal.total if c.proposal is not None else 0)
                    for c in members
                )

        trips_saved = max(0, member_count - 1)

        solo_total = food_total + member_count * DELIVERY_FEE
        pooled_total = food_total + DELIVERY_FEE
        solo_per_head = solo_total // member_count
        pooled_per_head = pooled_total // member_count
        saving_per_head = solo_per_head - pooled_per_head
        saving_pct = (saving_per_head / solo_per_head) if solo_per_head > 0 else 0.0
        delivery_fees_saved = trips_saved * DELIVERY_FEE
        co2_saved = round(trips_saved * CO2_KG_PER_TRIP, 1)

        headline = (
            f"Pool {member_count} students → "
            f"save ₹{saving_per_head}/head, "
            f"{trips_saved} trip{'s' if trips_saved != 1 else ''}, "
            f"{co2_saved} kg CO₂"
        )

        return PoolEconomics(
            circle_id=circle_id,
            pool_id=pool_id,
            member_count=member_count,
            trips_saved=trips_saved,
            food_total=food_total,
            delivery_fee=DELIVERY_FEE,
            solo_cost_per_head=solo_per_head,
            pooled_cost_per_head=pooled_per_head,
            saving_per_head=saving_per_head,
            saving_pct=round(saving_pct, 3),
            delivery_fees_saved=delivery_fees_saved,
            co2_kg_saved=co2_saved,
            headline=headline,
        )


def get_economics_calculator() -> EconomicsCalculator:
    from app.store.memory import get_store
    return EconomicsCalculator(get_store())
