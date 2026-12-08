"""Mock data router — GET /mocks/{name}.

Serves the hand-built mock for each endpoint so Dev B can build every screen
against realistic, contract-shaped JSON before the real backend logic lands
(M4+). The mocks are generated from real model instances by
``app.tools.seed_mocks`` and committed to ``contract/mocks/``.

Once the real endpoints are implemented, the frontend flips ``USE_MOCKS=false``
and the same shapes come from the live routes instead. The mock files stay in
the repo as a frozen snapshot of the Friday-10-pm hero journey for the demo
video (DEMO_MODE fallback).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Dict

from fastapi import APIRouter, HTTPException, status

from app.models.schemas import ErrorBody

router = APIRouter()

# contract/mocks/ lives at the repo root, two levels up from backend/.
_MOCKS_DIR = Path(__file__).resolve().parents[3] / "contract" / "mocks"


def _load_mock(name: str) -> Dict:
    """Load a mock JSON by name. Raises 404 if the file is missing."""
    path = _MOCKS_DIR / f"{name}.json"
    if not path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=ErrorBody(
                error={
                    "code": "mock_not_found",
                    "message": (
                        f"No mock named '{name}'. Run "
                        f"`python -m app.tools.seed_mocks` to regenerate. "
                        f"Available: see contract/mocks/."
                    ),
                }
            ).model_dump(),
        )
    return json.loads(path.read_text(encoding="utf-8"))


@router.get("/mocks", tags=["mocks"])
def list_mocks() -> Dict:
    """List every available mock name — handy for Dev B's API client."""
    if not _MOCKS_DIR.exists():
        return {"mocks": []}
    names = sorted(p.stem for p in _MOCKS_DIR.glob("*.json"))
    return {"mocks": names, "count": len(names)}


@router.get("/mocks/{name}", tags=["mocks"])
def get_mock(name: str) -> Dict:
    """Return the mock JSON for one endpoint. Use this while real routes return 501."""
    return _load_mock(name)
