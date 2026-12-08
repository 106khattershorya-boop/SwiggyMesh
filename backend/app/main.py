"""FastAPI application entry point.

Run locally with::

    uvicorn app.main:app --reload

The API is served at http://localhost:8000 and the interactive docs at
http://localhost:8000/docs. Later milestones mount their routers here.
"""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.health import router as health_router
from app.api import circles, proposals, pools, orders, suggestions, mocks
from app.config import get_settings

settings = get_settings()

app = FastAPI(
    title="Swiggy Circles API",
    description=(
        "The campus ordering network — an AI agent that gets a hostel to agree "
        "on dinner, and a pooled delivery that makes it cheaper for everyone. "
        "Food for Thought 2.0 prototype."
    ),
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/", tags=["root"])
def root() -> dict:
    """Service root — quick pointer to the docs and the current mode."""
    return {
        "app": settings.app_name,
        "version": app.version,
        "mcp_mode": settings.mcp_mode,
        "demo_mode": settings.demo_mode,
        "docs": "/docs",
    }


# Routers ----------------------------------------------------------------
app.include_router(health_router, tags=["health"])
app.include_router(circles.router, tags=["circles"])
app.include_router(proposals.router, tags=["proposals"])
app.include_router(pools.router, tags=["pools"])
app.include_router(orders.router, tags=["orders"])
app.include_router(suggestions.router, tags=["suggestions"])
app.include_router(mocks.router, tags=["mocks"])
