"""Cross-sell suggestion generator (M10).

Produces the two card types the demo shows after an order is placed:

    1. instamart — a snack/drink add-on that arrives with the rider. Priced
       so it's an impulse buy (₹40-80). The subtitle ties it to the pooled
       delivery ("arrives with the rider").
    2. dineout   — a weekend outing at a campus café, with a circle-specific
       discount. Price is null (it's a reservation, not a purchase).

The cards are deterministic per circle: same circle + time-of-day → same
cards, so the demo is reproducible. The "personalisation" is light (hostel
name in the dineout subtitle, time-of-day picks the snack category) — this
is a prototype, not a recommender model.
"""
from __future__ import annotations

import zlib
from datetime import datetime, timezone
from typing import List

from app.models.schemas import CrossSellCard, Suggestions
from app.store.memory import MemoryStore


# --------------------------------------------------------------------------
# Deterministic snack catalogue (Instamart add-ons)
# --------------------------------------------------------------------------

# Picked by time-of-day so the suggestion feels contextual. Each entry is
# (title, subtitle, price). Prices are impulse-buy range (₹40-80).
_SNACKS_BY_HOUR = {
    "late_night": [  # 22:00-04:00
        ("Midnight chips & dip", "Add to your pooled order — arrives with the rider", 60),
        ("Cold coffee can", "For the wait — arrives with the rider", 55),
    ],
    "morning": [  # 05:00-10:00
        ("Fresh fruit cup", "Add to your order — arrives with the rider", 70),
        ("Yogurt & granola", "Add to your order — arrives with the rider", 65),
    ],
    "afternoon": [  # 11:00-16:00
        ("Ice cream bar", "Add to your pooled order — arrives with the rider", 50),
        ("Cold chai bottle", "Add to your order — arrives with the rider", 45),
    ],
    "evening": [  # 17:00-21:00
        ("Masala chips & dip", "Add to your pooled order — arrives with the rider", 60),
        ("Cold coffee can", "For the wait — arrives with the rider", 55),
    ],
}


def _time_bucket(now: datetime) -> str:
    """Map an hour-of-day to a snack category bucket."""
    h = now.hour
    if h >= 22 or h < 5:
        return "late_night"
    if h < 11:
        return "morning"
    if h < 17:
        return "afternoon"
    return "evening"


# --------------------------------------------------------------------------
# Dineout outing catalogue (weekend reservation)
# --------------------------------------------------------------------------

# One campus café per hostel cluster. The discount is circle-specific so the
# card feels personalised. price=None (reservation, not a purchase).
_DINEOUT_VENUES = [
    ("Campus Café", "10% off for the {hostel} circle this Saturday"),
    ("The Mess Table", "15% off for the {hostel} circle this weekend"),
    ("Study Break Bistro", "Free dessert for the {hostel} circle this Friday"),
]


# --------------------------------------------------------------------------
# Generator
# --------------------------------------------------------------------------

class SuggestionGenerator:
    """Builds the cross-sell cards for a circle.

    Deterministic: the snack is picked by (time-of-day bucket, circle_id
    hash) so the same circle at the same hour always gets the same card.
    The dineout venue rotates by circle_id hash.
    """

    def __init__(self, store: MemoryStore) -> None:
        self.store = store

    def generate(self, circle_id: str, now: datetime | None = None) -> Suggestions:
        now = now or datetime.now(timezone.utc)
        circle = self.store.get_circle(circle_id)
        if circle is None:
            raise KeyError(circle_id)

        hostel_label = circle.hostel  # e.g. "H1"
        bucket = _time_bucket(now)
        snacks = _SNACKS_BY_HOUR[bucket]
        # Deterministic pick: hash the circle_id so different circles in the
        # same hour get different snacks (feels less templated).
        # crc32, not hash(): Python's str hash is salted per process, which
        # would change the card on every server restart.
        h = zlib.crc32(circle_id.encode("utf-8"))
        idx = h % len(snacks)
        title, sub, price = snacks[idx]

        instamart = CrossSellCard(
            kind="instamart",
            title=title,
            subtitle=sub,
            price=price,
            cta="Add snacks",
        )

        venue_idx = h % len(_DINEOUT_VENUES)
        venue_name, venue_sub_template = _DINEOUT_VENUES[venue_idx]
        dineout = CrossSellCard(
            kind="dineout",
            title=f"Weekend outing at {venue_name}",
            subtitle=venue_sub_template.format(hostel=hostel_label),
            price=None,
            cta="Reserve",
        )

        return Suggestions(circle_id=circle_id, cards=[instamart, dineout])


# --------------------------------------------------------------------------
# Module-level accessor
# --------------------------------------------------------------------------

def get_suggestion_generator() -> SuggestionGenerator:
    from app.store.memory import get_store
    return SuggestionGenerator(get_store())
