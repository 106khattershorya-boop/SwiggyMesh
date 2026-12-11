"""Test isolation: the suite must not depend on a developer's .env or shell.

pydantic-settings lets real environment variables override the .env file, so
every setting a test relies on is pinned here to its default before each test.
Tests that need a different value use ``monkeypatch.setenv`` (never ``delenv``,
which would let the developer's .env leak back in).
"""
from __future__ import annotations

import pytest

from app.config import get_settings

_DEFAULTS = {
    "MCP_MODE": "seed",
    "DEMO_MODE": "false",
    "ENABLE_DEV_ROUTES": "false",
    "LLM_MODE": "auto",
    "LLM_PROVIDER": "auto",
    "LLM_API_KEY": "",
    "LLM_MODEL": "",
    "LLM_BASE_URL": "",
    "SEED_TRACK_STEP_SECONDS": "8",
}


@pytest.fixture(autouse=True)
def _isolated_settings(monkeypatch):
    for key, value in _DEFAULTS.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
