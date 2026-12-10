"""Structured logging + metrics (Sun 13: "logging for metrics").

Two pieces:

1. :func:`configure_logging` — installs a single JSON-line handler on the
   root logger so every request, agent step and business event emits one
   structured line. JSON (not free text) so it can be scraped by a metrics
   pipeline without regex. Levels controlled by ``LOG_LEVEL`` env var
   (default INFO).

2. :class:`Metrics` — a process-wide counter for the numbers the demo video
   and slide 4 quote: ``proposals_generated``, ``pool_matches``,
   ``trips_saved``, ``orders_placed``, ``cross_sells_suggested``. Exposed at
   ``GET /metrics`` as a simple JSON snapshot. In-memory only (matches the
   rest of the store); sufficient for a 7-day prototype.

Design notes
------------
- We avoid third-party deps (structlog, prometheus_client) to keep
  ``requirements.txt`` lean for a prototype; ``logging`` + ``json`` is enough.
- The counter is intentionally not thread-safe with locks — FastAPI runs
  sync routes in a threadpool, but for a single-process demo the small race
  on ``+=`` is acceptable and the count is never used for billing.
"""
from __future__ import annotations

import json
import logging
import os
import sys
import time
from typing import Any, Dict


# --------------------------------------------------------------------------
# Logging configuration
# --------------------------------------------------------------------------

_CONFIGURED = False


class JsonFormatter(logging.Formatter):
    """One JSON object per log line: ts, level, logger, msg, +extra fields."""

    def format(self, record: logging.LogRecord) -> str:
        payload: Dict[str, Any] = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(record.created))
            + f".{int(record.msecs):03d}Z",
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        # Pull any extra attributes the caller attached via logger.info(..., extra=...).
        for key, value in record.__dict__.items():
            if key in ("args", "msg", "levelname", "levelno", "pathname", "filename",
                       "module", "exc_info", "exc_text", "stack_info", "lineno",
                       "funcName", "created", "msecs", "relativeCreated", "thread",
                       "threadName", "processName", "process", "name", "taskName"):
                continue
            payload[key] = value
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


def configure_logging() -> None:
    """Install the JSON handler once. Safe to call multiple times."""
    global _CONFIGURED
    if _CONFIGURED:
        return
    level = os.environ.get("LOG_LEVEL", "INFO").upper()
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]  # replace any default handlers
    root.setLevel(level)
    # uvicorn / fastapi loggers propagate to root; quiet their noise a notch.
    for noisy in ("uvicorn.access", "uvicorn.error", "fastapi"):
        logging.getLogger(noisy).setLevel(level)
    _CONFIGURED = True


def get_logger(name: str) -> logging.Logger:
    """Return a logger; ensure configuration is installed."""
    configure_logging()
    return logging.getLogger(name)


# --------------------------------------------------------------------------
# Metrics counter
# --------------------------------------------------------------------------

class Metrics:
    """Process-wide business-event counter.

    Increment from any service via :func:`metrics`. Snapshot via
    :meth:`snapshot`. Reset via :meth:`reset` (tests).
    """

    _instance: "Metrics | None" = None

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.counters: Dict[str, int] = {
            "proposals_generated": 0,
            "pool_matches": 0,
            "trips_saved": 0,
            "orders_placed": 0,
            "cross_sells_suggested": 0,
            "circles_created": 0,
            "signals_received": 0,
        }
        self.started_at = time.time()

    def inc(self, name: str, amount: int = 1) -> None:
        if name not in self.counters:
            self.counters[name] = 0
        self.counters[name] += amount

    def snapshot(self) -> Dict[str, Any]:
        return {
            "uptime_seconds": round(time.time() - self.started_at, 1),
            "counters": dict(self.counters),
        }


_metrics: Metrics | None = None


def metrics() -> Metrics:
    """Return the process-wide Metrics singleton."""
    global _metrics
    if _metrics is None:
        _metrics = Metrics()
    return _metrics


def reset_metrics() -> None:
    """Drop the cached Metrics singleton (tests)."""
    global _metrics
    _metrics = None
