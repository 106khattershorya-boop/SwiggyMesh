"""FastAPI application entry point.

Run locally with::

    uvicorn app.main:app --reload

The API is served at http://localhost:8000 and the interactive docs at
http://localhost:8000/docs. Later milestones mount their routers here.
"""
from __future__ import annotations

import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.errors import ContractError, contract_error_handler
from app.api.health import router as health_router
from app.api import auth, circles, proposals, pools, orders, suggestions, mocks, agent
from app.config import get_settings
from app.logging_config import configure_logging, get_logger, metrics
from app.services.demo_seed import seed_if_demo_mode
from app.store.memory import get_store
from app.tools.mcp_client import reset_seed_state

# Configure structured JSON logging as early as possible so every line that
# follows (settings load, lifespan, request handling) goes through it.
configure_logging()
log = get_logger("app.main")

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
        log.info("demo seeded", extra={"circle_id": "c_h1_late_night"})
    log.info(
        "startup complete",
        extra={"mcp_mode": settings.mcp_mode, "demo_mode": settings.demo_mode},
    )
    yield
    log.info("shutdown")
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
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def request_logging_middleware(request: Request, call_next):
    """Log every request as one structured line: method, path, status, ms.

    Excludes ``/metrics`` itself to avoid a log storm when scraped.
    """
    start = time.perf_counter()
    response = await call_next(request)
    elapsed_ms = round((time.perf_counter() - start) * 1000, 1)
    path = request.url.path
    if path != "/metrics":  # don't log the health-of-logging probe
        log.info(
            "request",
            extra={
                "method": request.method,
                "path": path,
                "status": response.status_code,
                "ms": elapsed_ms,
            },
        )
    return response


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
        "docs": "/docs",
    }


@app.get("/metrics", tags=["metrics"])
def get_metrics() -> dict:
    """Business-event counters for the demo video + slide 4.

    In-memory only (matches the rest of the store); resets on restart. The
    counters track the numbers the demo leads with: proposals generated,
    pools matched, trips saved, orders placed, cross-sells suggested.
    """
    return metrics().snapshot()


# Routers ----------------------------------------------------------------
app.include_router(health_router, tags=["health"])
app.include_router(auth.router, tags=["auth"])
app.include_router(circles.router, tags=["circles"])
app.include_router(proposals.router, tags=["proposals"])
app.include_router(agent.router, tags=["agent"])
app.include_router(pools.router, tags=["pools"])
app.include_router(orders.router, tags=["orders"])
app.include_router(suggestions.router, tags=["suggestions"])
app.include_router(mocks.router, tags=["mocks"])
