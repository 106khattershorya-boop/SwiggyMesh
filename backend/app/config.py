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

    # LLM mode for the M7 agent:
    #   "live" = always call the configured provider (errors surface),
    #   "stub" = deterministic canned replies (tests / offline),
    #   "auto" = live when an API key is configured (or the legacy z-ai CLI
    #            exists), otherwise stub. GET / reports which one is active.
    # The agent's graph logic is identical in all modes — only the
    # conversational text comes from the LLM.
    llm_mode: str = "auto"

    # Provider for live mode: "anthropic" | "openai" (any OpenAI-compatible
    # endpoint: OpenAI, Groq, OpenRouter, Gemini's OpenAI endpoint, local
    # Ollama...) | "zai" (legacy CLI) | "auto" (infer from the key / base URL).
    llm_provider: str = "auto"
    llm_api_key: str = ""
    llm_model: str = ""  # empty → a sensible default per provider
    llm_base_url: str = ""  # empty → the provider's default
    llm_timeout: float = 45.0
    llm_max_tokens: int = 600

    # when true, fixed seeds + cached proposal → repeatable demo video
    demo_mode: bool = False

    # Seed/simulated mode: seconds each tracking stage lasts, so the tracking
    # screen visibly advances placed → accepted → preparing → picked_up →
    # delivered. 8s × 5 stages ≈ 40 s for a demo take. Ignored in live mode.
    seed_track_step_seconds: float = 8.0

    # Enables POST /dev/reset outside DEMO_MODE (never enable in production).
    enable_dev_routes: bool = False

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

    # Safety: live mode places REAL cash-on-delivery orders. Placing is refused
    # unless this is true, so a stray click during testing can't order food.
    swiggy_allow_live_orders: bool = False

    # Allow the frontend from a phone/laptop on the same Wi-Fi (private-network
    # origins such as http://192.168.x.x:5173). Prototype convenience only.
    cors_allow_lan: bool = True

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
