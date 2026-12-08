"""Uniform error handling for the API.

Every 4xx/5xx that originates in our code returns the ``ErrorBody`` envelope::

    {"error": {"code": "...", "message": "..."}"}

FastAPI's own validation errors (422 from pydantic) keep their default shape —
those are request-shape problems, not application errors, and Dev B's client
already handles them via the standard ``detail`` array.

Usage in a route::

    from app.api.errors import not_found, conflict

    rec = store.get_circle(circle_id)
    if rec is None:
        raise not_found("circle", circle_id)
"""
from __future__ import annotations

from fastapi import HTTPException, Request, status
from fastapi.responses import JSONResponse

from app.models.schemas import ErrorBody


class ContractError(HTTPException):
    """An HTTPException whose detail is always an ``ErrorBody`` dict.

    Raising this anywhere in a route produces the uniform envelope via the
    handler registered in ``app.main``.
    """

    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(
            status_code=status_code,
            detail=ErrorBody(error={"code": code, "message": message}).model_dump(),
        )


# --------------------------------------------------------------------------
# Constructors for the common cases
# --------------------------------------------------------------------------

def not_found(resource: str, identifier: str) -> ContractError:
    return ContractError(
        status_code=status.HTTP_404_NOT_FOUND,
        code="not_found",
        message=f"No {resource} with id '{identifier}'.",
    )


def conflict(code: str, message: str) -> ContractError:
    return ContractError(
        status_code=status.HTTP_409_CONFLICT,
        code=code,
        message=message,
    )


def bad_request(code: str, message: str) -> ContractError:
    return ContractError(
        status_code=status.HTTP_400_BAD_REQUEST,
        code=code,
        message=message,
    )


def raise_not_implemented(endpoint: str) -> None:
    """For stub routes whose real logic lands in a later milestone."""
    raise ContractError(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        code="not_implemented",
        message=(
            f"{endpoint} is declared in the contract but not yet implemented. "
            f"Use GET /mocks/{endpoint} for mock data."
        ),
    )


# --------------------------------------------------------------------------
# Handler — registered in app.main so every ContractError returns ErrorBody
# --------------------------------------------------------------------------

async def contract_error_handler(request: Request, exc: ContractError) -> JSONResponse:
    """Convert a ContractError into the uniform ErrorBody JSON response."""
    # exc.detail is already an ErrorBody dict (set in __init__)
    return JSONResponse(status_code=exc.status_code, content=exc.detail)
