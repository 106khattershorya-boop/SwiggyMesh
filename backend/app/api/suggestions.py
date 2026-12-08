"""Cross-sell suggestion route."""
from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.models.schemas import Suggestions

from app.api.circles import _not_implemented

router = APIRouter()


@router.get("/suggestions/{circle_id}", response_model=Suggestions)
def suggestions(circle_id: str) -> JSONResponse:
    """Cross-sell (Instamart snack, Dineout outing)."""
    return _not_implemented("suggestions")
