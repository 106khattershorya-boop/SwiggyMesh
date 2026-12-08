"""Pool matching route.

M4: still a stub. Real matcher lands in M8 (pooling).
"""
from __future__ import annotations

from fastapi import APIRouter

from app.api.errors import raise_not_implemented
from app.models.schemas import Pool, PoolMatchIn

router = APIRouter()


@router.post("/pools/match", response_model=Pool)
def match_pool(body: PoolMatchIn) -> Pool:
    """Match with other circles in the same window."""
    raise raise_not_implemented("pools_match")
