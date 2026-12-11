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

Three-sided model (slide 4 waterfall) — every constant below is ASSUMED and
is echoed back in the response (``assumptions``, ``inputs_are_assumed``) so the
UI can label it. Swap in measured numbers from the pooling experiment:
    STUDENT_DISCOUNT_PCT       = 3 %   of food total, given to a pooled group
    RIDER_PAY_PER_TRIP         = ₹30   rider payout for one delivery trip
    RIDER_BATCH_BONUS_PER_EXTRA= ₹5    extra rider pay per additional order batched
    OPS_COST_PER_TRIP          = ₹20   Swiggy cost per trip (dispatch, support, payments)
    COMMISSION_PCT             = 20 %  Swiggy commission on food value
    RIDER_MINUTES_PER_TRIP     = 25    rider time for one trip (pooled = same trip, one gate drop)

    rider_solo        = N × RIDER_PAY_PER_TRIP
    rider_pooled      = RIDER_PAY_PER_TRIP + (N−1) × RIDER_BATCH_BONUS_PER_EXTRA
    swiggy_solo       = commission + N × (DELIVERY_FEE − RIDER_PAY − OPS_COST)
    swiggy_pooled     = commission + DELIVERY_FEE − discount − rider_pooled − OPS_COST
"""
from __future__ import annotations

from app.models.schemas import EconomicsLine, PoolEconomics
from app.store.memory import MemoryStore

# Prototype assumptions — single source of truth for the economics model.
DELIVERY_FEE = 40  # ₹ per Swiggy delivery trip
CO2_KG_PER_TRIP = 0.5  # kg CO₂ per ~3 km two-wheeler delivery
STUDENT_DISCOUNT_PCT = 0.03  # pool promo, share of food total
RIDER_PAY_PER_TRIP = 30  # ₹ rider payout per delivery trip
RIDER_BATCH_BONUS_PER_EXTRA = 5  # ₹ per extra order batched into one trip
OPS_COST_PER_TRIP = 20  # ₹ Swiggy ops cost per trip
COMMISSION_PCT = 0.20  # Swiggy commission on food value
RIDER_MINUTES_PER_TRIP = 25  # ₹/hour is earnings ÷ time on the trip (one gate drop either way)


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

        # ---- three-sided model ------------------------------------------
        discount_total = int(round(food_total * STUDENT_DISCOUNT_PCT)) if member_count > 1 else 0
        discount_per_head = discount_total // member_count
        extra_orders = member_count - 1
        rider_solo = member_count * RIDER_PAY_PER_TRIP
        rider_bonus = extra_orders * RIDER_BATCH_BONUS_PER_EXTRA
        rider_pooled = RIDER_PAY_PER_TRIP + rider_bonus
        rider_solo_hourly = int(round(RIDER_PAY_PER_TRIP * 60 / RIDER_MINUTES_PER_TRIP))
        rider_pooled_hourly = int(round(rider_pooled * 60 / RIDER_MINUTES_PER_TRIP))
        commission = int(round(food_total * COMMISSION_PCT))
        swiggy_solo = commission + member_count * (DELIVERY_FEE - RIDER_PAY_PER_TRIP - OPS_COST_PER_TRIP)
        swiggy_pooled = (
            commission + DELIVERY_FEE - discount_total - rider_pooled - OPS_COST_PER_TRIP
        )
        waterfall = [
            EconomicsLine(party="student", label="Delivery fees saved", amount=delivery_fees_saved),
            EconomicsLine(party="student", label="Pool discount", amount=discount_total),
            EconomicsLine(party="rider", label="Batch bonus", amount=rider_bonus),
            EconomicsLine(party="rider", label="Earnings per hour (₹)", amount=rider_pooled_hourly - rider_solo_hourly),
            EconomicsLine(party="swiggy", label="Net margin change", amount=swiggy_pooled - swiggy_solo),
            EconomicsLine(party="planet", label="CO₂ avoided (kg)", amount=co2_saved),
        ]
        assumptions = {
            "delivery_fee": DELIVERY_FEE,
            "co2_kg_per_trip": CO2_KG_PER_TRIP,
            "student_discount_pct": STUDENT_DISCOUNT_PCT,
            "rider_pay_per_trip": RIDER_PAY_PER_TRIP,
            "rider_batch_bonus_per_extra_order": RIDER_BATCH_BONUS_PER_EXTRA,
            "ops_cost_per_trip": OPS_COST_PER_TRIP,
            "commission_pct": COMMISSION_PCT,
            "rider_minutes_per_trip": RIDER_MINUTES_PER_TRIP,
        }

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
            student_discount_total=discount_total,
            student_discount_per_head=discount_per_head,
            total_saving_per_head=saving_per_head + discount_per_head,
            rider_solo_earnings=rider_solo,
            rider_pooled_earnings=rider_pooled,
            rider_batch_bonus=rider_bonus,
            rider_solo_hourly=rider_solo_hourly,
            rider_pooled_hourly=rider_pooled_hourly,
            swiggy_solo_net_margin=swiggy_solo,
            swiggy_pooled_net_margin=swiggy_pooled,
            swiggy_margin_delta=swiggy_pooled - swiggy_solo,
            waterfall=waterfall,
            assumptions=assumptions,
            inputs_are_assumed=True,
        )


def get_economics_calculator() -> EconomicsCalculator:
    from app.store.memory import get_store
    return EconomicsCalculator(get_store())
