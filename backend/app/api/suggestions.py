"""Cross-sell suggestion route.

M10: real implementation. ``GET /suggestions/{circle_id}`` returns two
cards — an Instamart snack add-on (priced, arrives with the rider) and a
Dineout weekend outing (reservation, hostel-specific discount). The cards
are deterministic per circle + time-of-day so the demo is reproducible.

See ``app.services.suggestions`` for the generator.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.errors import not_found
from app.logging_config import get_logger, metrics
from app.models.schemas import Suggestions
from app.services.suggestions import SuggestionGenerator
from app.store.memory import MemoryStore, get_store

router = APIRouter()
log = get_logger("app.api.suggestions")


def _generator(store: MemoryStore = Depends(get_store)) -> SuggestionGenerator:
    return SuggestionGenerator(store)


@router.get("/suggestions/{circle_id}", response_model=Suggestions)
def suggestions(
    circle_id: str,
    gen: SuggestionGenerator = Depends(_generator),
) -> Suggestions:
    """Cross-sell cards for the circle: an Instamart add-on + a Dineout outing."""
    if get_store().get_circle(circle_id) is None:
        raise not_found("circle", circle_id)
    cards = gen.generate(circle_id)
    metrics().inc("cross_sells_suggested")
    log.info(
        "cross-sell suggested",
        extra={"circle_id": circle_id, "cards": len(cards.cards)},
    )
    return cards
