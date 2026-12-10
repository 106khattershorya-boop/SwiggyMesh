"""Shared pytest fixtures for the Swiggy Circles backend suite.

The per-test-file ``_isolated`` fixtures reset the in-memory store and MCP
seed state. This conftest adds one more autouse reset the per-file fixtures
don't cover: the process-wide :class:`Metrics` counter introduced with
structured logging (Sun 13). Without it, counters leak across tests and make
``/metrics`` assertions flaky.

Kept here (not in each file) so every test — present and future — gets the
reset for free.
"""
from __future__ import annotations

import logging

import pytest

from app.logging_config import reset_metrics


@pytest.fixture(autouse=True)
def _reset_metrics_between_tests():
    """Drop the cached Metrics singleton before and after every test, and
    quiet the structured logger so failure output stays readable."""
    logging.getLogger().setLevel(logging.WARNING)
    reset_metrics()
    yield
    reset_metrics()
