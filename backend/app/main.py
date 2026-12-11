"""FastAPI application entry point.

Run locally with::

    uvicorn app.main:app --reload

The API is served at http://localhost:8000 and the interactive docs at
http://localhost:8000/docs. Later milestones mount their routers here.
"""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.errors import ContractError, contract_error_handler
from app.api.health import router as health_router
from app.api import auth, circles, proposals, restaurants, pools, orders, suggestions, mocks, agent, dev
from app.config import get_settings
from app.services.demo_seed import seed_if_demo_mode
from app.store.memory import get_store
from app.tools.llm_client import get_llm_client
from app.tools.mcp_client import reset_seed_state

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Boot lifecycle: seed the demo circle if DEMO_MODE is on."""
    # Always start from a clean store (the process is fresh anyway, but this
    # makes --reload behaviour predictable).
    get_store().reset()
    reset_seed_state()
    seeded = seed_if_demo_mode()
    if seeded:
        print("[demo] seeded hero circle c_h1_late_night (DEMO_MODE=true)")
    yield
    # nothing to tear down for the prototype


app = FastAPI(
    title="Swiggy Circles API",
    description=(
        "The campus ordering network — an AI agent that gets a hostel to agree "
        "on dinner, and a pooled delivery that makes it cheaper for everyone. "
        "Food for Thought 2.0 prototype."
    ),
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_origin_regex=(
        r"^https?://(192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+|172\.(1[6-9]|2\d|3[01])\.\d+\.\d+)(:\d+)?$"
        if settings.cors_allow_lan else None
    ),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Uniform ErrorBody envelope for every ContractError raised in a route.
app.add_exception_handler(ContractError, contract_error_handler)


@app.get("/", tags=["root"])
def root() -> dict:
    """Service root — quick pointer to the docs and the current mode."""
    return {
        "app": settings.app_name,
        "version": app.version,
        "mcp_mode": settings.mcp_mode,
        "demo_mode": settings.demo_mode,
        "llm": get_llm_client().describe(),
        "docs": "/docs",
    }


# Routers ----------------------------------------------------------------
app.include_router(health_router, tags=["health"])
app.include_router(auth.router, tags=["auth"])
app.include_router(circles.router, tags=["circles"])
app.include_router(proposals.router, tags=["proposals"])
app.include_router(restaurants.router, tags=["restaurants"])
app.include_router(agent.router, tags=["agent"])
app.include_router(pools.router, tags=["pools"])
app.include_router(orders.router, tags=["orders"])
app.include_router(suggestions.router, tags=["suggestions"])
app.include_router(mocks.router, tags=["mocks"])
app.include_router(dev.router, tags=["dev"])
