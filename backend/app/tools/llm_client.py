"""Thin LLM client wrapping the ``z-ai chat`` CLI.

Why subprocess + CLI rather than the SDK directly?
    The z-ai-web-dev-sdk is a Node package. Calling it from Python via a
    subprocess keeps the backend a pure-Python process (no Node-sidecar,
    no extra event-loop bridging) and lets us swap the model without
    touching agent code. The trade-off is per-call latency (~1-3s); for a
    prototype demo that's fine.

Stub mode:
    Set ``LLM_MODE=stub`` (or rely on the default when the CLI is absent)
    and :meth:`LLMClient.chat` returns a deterministic canned reply instead
    of calling the network. Tests use this so the suite stays offline and
    deterministic.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from app.config import get_settings


@dataclass
class LLMResponse:
    """Normalized response from the LLM."""
    content: str
    model: str
    raw: dict


class LLMError(RuntimeError):
    """Raised when the LLM call fails (CLI missing, network error, bad output)."""


class LLMClient:
    """Calls ``z-ai chat`` and normalizes the OpenAI-shaped response.

    Construct once per request (or use :func:`get_llm_client`). The client
    is cheap — no persistent connection.
    """

    def __init__(self, mode: Optional[str] = None) -> None:
        s = get_settings()
        self.mode = mode or getattr(s, "llm_mode", "auto")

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

        return self._call_cli(prompt, system)

    def chat_json(self, prompt: str, system: Optional[str] = None) -> dict:
        """Like :meth:`chat` but parses the content as JSON.

        The agent uses this when it needs structured output (e.g. extracted
        preferences). Falls back to a best-effort parse: if the model wraps
        JSON in ```json ... ``` fences or prose, we extract the first
        ``{...}`` block.
        """
        resp = self.chat(prompt, system)
        return _extract_json(resp.content)

    # ------------------------------------------------------------------
    # Stub mode (deterministic, offline)
    # ------------------------------------------------------------------

    def _is_stub(self) -> bool:
        if self.mode == "stub":
            return True
        if self.mode == "auto":
            # Auto falls back to stub if the CLI binary isn't on PATH.
            return shutil.which("z-ai") is None
        return False  # "live" — always try the CLI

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
    # Live CLI call
    # ------------------------------------------------------------------

    def _call_cli(self, prompt: str, system: Optional[str]) -> LLMResponse:
        binary = shutil.which("z-ai")
        if binary is None:
            raise LLMError("z-ai CLI not found on PATH (set LLM_MODE=stub for offline).")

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
