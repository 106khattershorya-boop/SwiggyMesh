"""Application configuration.

All runtime knobs come from environment variables (or a local ``.env`` file).
A single :func:`get_settings` accessor caches the parsed settings so every
module reads the same values.
"""
from __future__ import annotations

from functools import lru_cache
from typing import List

from pydantic import computed_field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed settings for the Swiggy Circles backend."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "Swiggy Circles API"

    # "live" = call real Swiggy MCP, "seed" = use local seeded dataset,
    # "mock" = return canned contract/mocks/*.json (no logic).
    mcp_mode: str = "seed"

    # LLM mode for the M7 agent: "live" = call z-ai chat CLI, "stub" = use
    # deterministic canned replies (tests/offline), "auto" = stub if the
    # CLI is missing, else live. The agent's graph logic is identical in
    # all modes — only the conversational text comes from the LLM.
    llm_mode: str = "auto"

    # when true, fixed seeds + cached proposal → repeatable demo video
    demo_mode: bool = False

    # comma-separated list of allowed frontend origins (kept as a raw string so
    # pydantic-settings does not try to JSON-parse it from the .env file)
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # -- Swiggy MCP endpoints (only used when mcp_mode == "live") ------------
    # See docs/SWIGGY_MCP.md. All four servers share one auth realm.
    swiggy_food_url: str = "https://mcp.swiggy.com/food"
    swiggy_instamart_url: str = "https://mcp.swiggy.com/im"
    swiggy_dineout_url: str = "https://mcp.swiggy.com/dineout"
    # OAuth 2.1 + PKCE endpoints (same host as the MCP servers)
    swiggy_auth_base: str = "https://mcp.swiggy.com"

    # OAuth client + token storage. Tokens are NEVER written to .env by the
    # app; they live in a local token file (swiggy_token.json, gitignored) or
    # in memory. The .env only carries the client_id + redirect_uri.
    swiggy_client_id: str = ""
    swiggy_redirect_uri: str = "http://localhost:8000/auth/callback"
    # Path to the persisted token JSON (access + refresh + expires_at).
    # Defaults to backend/.swiggy_token.json — gitignored.
    swiggy_token_file: str = ".swiggy_token.json"

    # Request timeout for live MCP calls, in seconds.
    swiggy_request_timeout: float = 30.0

    @field_validator("mcp_mode")
    @classmethod
    def _valid_mcp_mode(cls, value: str) -> str:
        value = value.lower().strip()
        if value not in {"live", "seed", "mock"}:
            raise ValueError("MCP_MODE must be 'live', 'seed', or 'mock'")
        return value

    @computed_field  # type: ignore[prop-decorator]
    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return the cached :class:`Settings` instance."""
    return Settings()
