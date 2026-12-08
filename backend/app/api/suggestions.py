"""Cross-sell suggestion route.

M4: still a stub. Real cross-sell lands in M10.
"""
from __future__ import annotations

from fastapi import APIRouter

from app.api.errors import raise_not_implemented
from app.models.schemas import Suggestions

router = APIRouter()


@router.get("/suggestions/{circle_id}", response_model=Suggestions)
def suggestions(circle_id: str) -> Suggestions:
    """Cross-sell (Instamart snack, Dineout outing)."""
    raise raise_not_implemented("suggestions")
