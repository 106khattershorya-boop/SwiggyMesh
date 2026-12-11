"""LLM client for the Swiggy Circles agent (M7).

Providers (``LLM_PROVIDER``)
    anthropic  Anthropic Messages API (``LLM_API_KEY=sk-ant-...``).
    openai     Any OpenAI-compatible chat endpoint: OpenAI, Groq, OpenRouter,
               Gemini's OpenAI-compatible endpoint, a local Ollama server...
               Set ``LLM_BASE_URL`` for anything other than OpenAI itself.
    zai        Legacy: shells out to the ``z-ai chat`` CLI if it is installed.
    auto       (default) Infer: ``sk-ant-`` key -> anthropic; any other key or a
               base URL -> openai; no key but the z-ai CLI on PATH -> zai.

Modes (``LLM_MODE``)
    live  Always call the provider; failures raise :class:`LLMError`.
    stub  Deterministic canned replies — offline and for the test suite.
    auto  (default) live when a provider is configured, otherwise stub.
          ``GET /`` reports which one is active (``llm.effective``), so a
          missing key never silently turns the demo's "AI" into canned text.

The agent's graph logic is identical in every mode; only the conversational
text and the preference extraction come from the model.
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx

from app.config import get_settings

log = logging.getLogger(__name__)

DEFAULT_MODELS = {
    "anthropic": "claude-haiku-5-5",
    "openai": "gpt-4o-mini",
}
ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
OPENAI_BASE_URL = "https://api.openai.com/v1"


@dataclass
class LLMResponse:
    """Normalized response from the LLM."""
    content: str
    model: str
    raw: dict


class LLMError(RuntimeError):
    """Raised when the LLM call fails (CLI missing, network error, bad output)."""


class LLMClient:
    """Provider-backed chat client with a deterministic stub mode.

    Construct once per process (or use :func:`get_llm_client`). Each call is
    a single stateless HTTP request — no persistent connection.
    """

    def __init__(self, mode: Optional[str] = None) -> None:
        s = get_settings()
        self.mode = (mode or getattr(s, "llm_mode", "auto")).lower().strip()
        self._provider_setting = (getattr(s, "llm_provider", "auto") or "auto").lower().strip()
        self._api_key = getattr(s, "llm_api_key", "") or ""
        self._model_setting = getattr(s, "llm_model", "") or ""
        self._base_url = (getattr(s, "llm_base_url", "") or "").rstrip("/")
        self._timeout = float(getattr(s, "llm_timeout", 45.0))
        self._max_tokens = int(getattr(s, "llm_max_tokens", 600))

    # ------------------------------------------------------------------
    # Provider resolution
    # ------------------------------------------------------------------

    def provider(self) -> Optional[str]:
        """The provider that live mode would use, or None if none is configured."""
        p = self._provider_setting
        if p in ("anthropic", "openai", "zai"):
            return p
        # auto: infer from what is configured
        if self._api_key.startswith("sk-ant-"):
            return "anthropic"
        if self._api_key or self._base_url:
            return "openai"
        if shutil.which("z-ai"):
            return "zai"
        return None

    def model_name(self) -> str:
        prov = self.provider()
        return self._model_setting or DEFAULT_MODELS.get(prov or "", "unknown")

    def _is_stub(self) -> bool:
        if self.mode == "stub":
            return True
        if self.mode == "live":
            return False
        # auto → stub only when no provider is usable
        prov = self.provider()
        if prov is None:
            return True
        if prov in ("anthropic", "openai") and not (self._api_key or self._base_url):
            return True  # explicit provider but no key / local endpoint
        return False

    def describe(self) -> Dict[str, Any]:
        """Small status blob for ``GET /`` so the UI/video can state what is live."""
        stub = self._is_stub()
        return {
            "mode_setting": self.mode,
            "effective": "stub" if stub else "live",
            "provider": None if stub else self.provider(),
            "model": "stub" if stub else self.model_name(),
        }

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def chat(self, prompt: str, system: Optional[str] = None) -> LLMResponse:
        """One-shot completion. Returns the assistant's message content.

        In stub mode, returns a deterministic placeholder so the agent's
        graph logic can be tested without a live model.
        """
        if self._is_stub():
            return self._stub_reply(prompt, system)
        prov = self.provider()
        if prov == "anthropic":
            return self._call_anthropic(prompt, system)
        if prov == "openai":
            return self._call_openai(prompt, system)
        if prov == "zai":
            return self._call_cli(prompt, system)
        raise LLMError(
            "LLM_MODE=live but no provider is configured. Set LLM_API_KEY "
            "(and optionally LLM_PROVIDER / LLM_MODEL / LLM_BASE_URL)."
        )

    def chat_json(self, prompt: str, system: Optional[str] = None) -> dict:
        """Like :meth:`chat` but parses the content as JSON.

        The agent uses this when it needs structured output (e.g. extracted
        preferences). Falls back to a best-effort parse: if the model wraps
        JSON in ```json ... ``` fences or prose, we extract the first
        ``{...}`` block.
        """
        if not self._is_stub():
            system = (system or "") + "\nRespond with a single JSON object and nothing else."
        resp = self.chat(prompt, system)
        return _extract_json(resp.content)

    # ------------------------------------------------------------------
    # Stub mode (deterministic, offline)
    # ------------------------------------------------------------------

    def _stub_reply(self, prompt: str, system: Optional[str]) -> LLMResponse:
        """Deterministic canned replies keyed off prompt content.

        The agent nodes pass a ``__node`` marker in the system prompt so the
        stub can return a sensible per-node answer. This lets the full graph
        run offline for tests.
        """
        sys_low = (system or "").lower()
        if "extract" in sys_low or "preference" in sys_low:
            # intake node: extract structured prefs from free text
            return LLMResponse(
                content=json.dumps({
                    "diet": "veg",
                    "budget": 200,
                    "time_limit_min": 45,
                    "craving": None,
                    "confidence": "high",
                }),
                model="stub",
                raw={"stub": True},
            )
        if "present" in sys_low or "summary" in sys_low:
            # optimise/cart node: present the proposal back to the user
            return LLMResponse(
                content="Here's the pooled proposal. Each member's share is within budget. Reply 'approve' to confirm or 'edit' to change.",
                model="stub",
                raw={"stub": True},
            )
        if "clarify" in sys_low or "ask" in sys_low:
            return LLMResponse(
                content="Could you tell me your budget and how soon you need the food?",
                model="stub",
                raw={"stub": True},
            )
        # default ack
        return LLMResponse(content="OK", model="stub", raw={"stub": True})

    # ------------------------------------------------------------------
    # Live provider calls (HTTP)
    # ------------------------------------------------------------------

    def _post(self, url: str, headers: Dict[str, str], payload: Dict[str, Any]) -> Dict[str, Any]:
        """POST JSON and return the decoded body; every failure -> LLMError."""
        try:
            r = httpx.post(url, headers=headers, json=payload, timeout=self._timeout)
        except httpx.HTTPError as e:
            raise LLMError(f"LLM request failed: {e}") from e
        if r.status_code >= 400:
            raise LLMError(f"LLM provider returned {r.status_code}: {r.text[:300]}")
        try:
            return r.json()
        except ValueError as e:
            raise LLMError(f"LLM provider returned non-JSON: {r.text[:200]}") from e

    def _call_anthropic(self, prompt: str, system: Optional[str]) -> LLMResponse:
        if not self._api_key:
            raise LLMError("LLM_API_KEY is not set (provider=anthropic).")
        url = self._base_url or ANTHROPIC_URL
        if not url.endswith("/messages"):
            url = url.rstrip("/") + "/v1/messages"
        payload: Dict[str, Any] = {
            "model": self.model_name(),
            "max_tokens": self._max_tokens,
            "messages": [{"role": "user", "content": prompt}],
        }
        if system:
            payload["system"] = system
        data = self._post(
            url,
            {
                "x-api-key": self._api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            payload,
        )
        try:
            content = "".join(
                b.get("text", "") for b in data["content"] if b.get("type") == "text"
            )
        except (KeyError, TypeError) as e:
            raise LLMError(f"Anthropic response missing content: {str(data)[:300]}") from e
        if not content:
            raise LLMError("Anthropic returned an empty reply.")
        return LLMResponse(content=content, model=data.get("model", self.model_name()), raw=data)

    def _call_openai(self, prompt: str, system: Optional[str]) -> LLMResponse:
        base = self._base_url or OPENAI_BASE_URL
        url = base if base.endswith("/chat/completions") else base + "/chat/completions"
        messages: List[Dict[str, str]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        headers = {"content-type": "application/json"}
        if self._api_key:
            headers["authorization"] = f"Bearer {self._api_key}"
        data = self._post(
            url,
            headers,
            {"model": self.model_name(), "messages": messages, "max_tokens": self._max_tokens},
        )
        try:
            content = data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as e:
            raise LLMError(f"OpenAI-style response missing content: {str(data)[:300]}") from e
        if not content:
            raise LLMError("The LLM returned an empty reply.")
        return LLMResponse(content=content, model=data.get("model", self.model_name()), raw=data)

    # ------------------------------------------------------------------
    # Legacy z-ai CLI call (LLM_PROVIDER=zai)
    # ------------------------------------------------------------------

    def _call_cli(self, prompt: str, system: Optional[str]) -> LLMResponse:
        binary = shutil.which("z-ai")
        if binary is None:
            raise LLMError("z-ai CLI not found on PATH (set LLM_API_KEY, or LLM_MODE=stub for offline).")

        cmd = [binary, "chat", "--prompt", prompt]
        if system:
            cmd += ["--system", system]

        # Write output to a temp file (the CLI's -o flag) so we get clean
        # JSON without stdout banner noise.
        with tempfile.NamedTemporaryFile(
            mode="r", suffix=".json", delete=False, dir="/tmp"
        ) as tmp:
            out_path = tmp.name
        cmd += ["-o", out_path]

        try:
            proc = subprocess.run(
                cmd, capture_output=True, text=True, timeout=60,
            )
        except subprocess.TimeoutExpired as e:
            os.unlink(out_path)
            raise LLMError("z-ai chat timed out after 60s") from e

        if proc.returncode != 0 or not os.path.exists(out_path):
            os.unlink(out_path)
            raise LLMError(
                f"z-ai chat failed (rc={proc.returncode}): {proc.stderr[-500:]}"
            )

        try:
            data = json.loads(Path(out_path).read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            raise LLMError(f"z-ai chat returned non-JSON: {e}") from e
        finally:
            os.unlink(out_path)

        try:
            content = data["choices"][0]["message"]["content"]
            model = data.get("model", "unknown")
        except (KeyError, IndexError) as e:
            raise LLMError(f"z-ai chat response missing content: {data}") from e

        return LLMResponse(content=content, model=model, raw=data)


# --------------------------------------------------------------------------
# Module-level accessor
# --------------------------------------------------------------------------

_client: Optional[LLMClient] = None


def get_llm_client() -> LLMClient:
    """Return a process-wide LLM client. Reset by tests via :func:`reset_llm_client`."""
    global _client
    if _client is None:
        _client = LLMClient()
    return _client


def reset_llm_client() -> None:
    """Drop the cached client so the next call picks up new settings (tests)."""
    global _client
    _client = None


# --------------------------------------------------------------------------
# JSON extraction helper
# --------------------------------------------------------------------------

def _extract_json(text: str) -> dict:
    """Pull the first JSON object out of a possibly-fenced/prose-wrapped string."""
    text = text.strip()
    # Strip ```json ... ``` fences
    if text.startswith("```"):
        lines = text.splitlines()
        # drop first fence line and last fence line
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines)
    # Try direct parse
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    # Fall back: first {...} balanced block
    start = text.find("{")
    if start == -1:
        raise LLMError(f"No JSON object in LLM response: {text[:200]}")
    depth = 0
    for i in range(start, len(text)):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(text[start : i + 1])
                except json.JSONDecodeError as e:
                    raise LLMError(f"LLM JSON block didn't parse: {e}") from e
    raise LLMError(f"Unbalanced JSON in LLM response: {text[:200]}")
