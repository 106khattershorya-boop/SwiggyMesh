"""Pool matching route."""
from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.models.schemas import Pool, PoolMatchIn

from app.api.circles import _not_implemented

router = APIRouter()


@router.post("/pools/match", response_model=Pool)
def match_pool(body: PoolMatchIn) -> JSONResponse:
    """Match with other circles in the same window."""
    return _not_implemented("pools_match")
