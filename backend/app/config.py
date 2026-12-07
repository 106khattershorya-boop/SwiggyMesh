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

    # "live" = call real Swiggy MCP, "seed" = use the local seeded dataset
    mcp_mode: str = "seed"

    # when true, fixed seeds + cached proposal → repeatable demo video
    demo_mode: bool = False

    # comma-separated list of allowed frontend origins (kept as a raw string so
    # pydantic-settings does not try to JSON-parse it from the .env file)
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    @field_validator("mcp_mode")
    @classmethod
    def _valid_mcp_mode(cls, value: str) -> str:
        value = value.lower().strip()
        if value not in {"live", "seed"}:
            raise ValueError("MCP_MODE must be 'live' or 'seed'")
        return value

    @computed_field  # type: ignore[prop-decorator]
    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return the cached :class:`Settings` instance."""
    return Settings()
