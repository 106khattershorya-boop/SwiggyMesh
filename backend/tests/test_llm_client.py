"""Tests for the provider-backed LLM client (no network: httpx is stubbed)."""
from __future__ import annotations

import httpx
import pytest

import app.tools.llm_client as lc
from app.config import get_settings
from app.tools.llm_client import LLMClient, LLMError


@pytest.fixture(autouse=True)
def _clean_settings(monkeypatch):
    """Isolate each test from the developer's .env / shell."""
    # (conftest.py already pins every LLM_* setting to its default.)
    monkeypatch.setattr(lc.shutil, "which", lambda name: None)  # no z-ai CLI
    get_settings.cache_clear()
    lc.reset_llm_client()
    yield
    get_settings.cache_clear()
    lc.reset_llm_client()


def _fake_response(status: int, body: dict):
    return httpx.Response(status, json=body, request=httpx.Request("POST", "http://x"))


def test_auto_without_key_is_stub_and_says_so(monkeypatch):
    monkeypatch.setenv("LLM_MODE", "auto")
    get_settings.cache_clear()
    c = LLMClient()
    assert c.describe()["effective"] == "stub"
    assert c.chat("hi", system="please extract preferences").model == "stub"


def test_auto_with_anthropic_key_goes_live(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "sk-ant-test")
    get_settings.cache_clear()
    d = LLMClient().describe()
    assert d["effective"] == "live" and d["provider"] == "anthropic"
    assert d["model"] == lc.DEFAULT_MODELS["anthropic"]


def test_auto_with_other_key_uses_openai_compatible(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "gsk_abc")
    monkeypatch.setenv("LLM_BASE_URL", "https://api.groq.com/openai/v1")
    monkeypatch.setenv("LLM_MODEL", "llama-3.3-70b-versatile")
    get_settings.cache_clear()
    d = LLMClient().describe()
    assert d["provider"] == "openai" and d["model"] == "llama-3.3-70b-versatile"


def test_stub_mode_wins_even_with_a_key(monkeypatch):
    monkeypatch.setenv("LLM_MODE", "stub")
    monkeypatch.setenv("LLM_API_KEY", "sk-ant-test")
    get_settings.cache_clear()
    assert LLMClient().describe()["effective"] == "stub"


def test_live_mode_without_provider_raises(monkeypatch):
    monkeypatch.setenv("LLM_MODE", "live")
    get_settings.cache_clear()
    with pytest.raises(LLMError):
        LLMClient().chat("hello")


def test_anthropic_call_shape_and_parsing(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "sk-ant-test")
    get_settings.cache_clear()
    seen = {}

    def fake_post(url, headers=None, json=None, timeout=None):
        seen.update(url=url, headers=headers, json=json)
        return _fake_response(200, {"model": "m", "content": [{"type": "text", "text": "hello there"}]})

    monkeypatch.setattr(lc.httpx, "post", fake_post)
    resp = LLMClient().chat("hi", system="be brief")
    assert resp.content == "hello there"
    assert seen["url"] == lc.ANTHROPIC_URL
    assert seen["headers"]["x-api-key"] == "sk-ant-test"
    assert seen["json"]["system"] == "be brief"
    assert seen["json"]["messages"] == [{"role": "user", "content": "hi"}]


def test_openai_call_shape_and_parsing(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("LLM_API_KEY", "sk-test")
    get_settings.cache_clear()
    seen = {}

    def fake_post(url, headers=None, json=None, timeout=None):
        seen.update(url=url, headers=headers, json=json)
        return _fake_response(200, {"model": "gpt", "choices": [{"message": {"content": "ok!"}}]})

    monkeypatch.setattr(lc.httpx, "post", fake_post)
    resp = LLMClient().chat("hi", system="sys")
    assert resp.content == "ok!"
    assert seen["url"] == "https://api.openai.com/v1/chat/completions"
    assert seen["headers"]["authorization"] == "Bearer sk-test"
    assert seen["json"]["messages"][0] == {"role": "system", "content": "sys"}


def test_http_error_becomes_llm_error(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "sk-ant-test")
    get_settings.cache_clear()
    monkeypatch.setattr(lc.httpx, "post", lambda *a, **k: _fake_response(401, {"error": "bad key"}))
    with pytest.raises(LLMError, match="401"):
        LLMClient().chat("hi")


def test_network_failure_becomes_llm_error(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "sk-ant-test")
    get_settings.cache_clear()

    def boom(*a, **k):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(lc.httpx, "post", boom)
    with pytest.raises(LLMError, match="request failed"):
        LLMClient().chat("hi")


def test_chat_json_extracts_fenced_json(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "sk-ant-test")
    get_settings.cache_clear()
    text = '```json\n{"diet": "veg", "budget": 150}\n```'
    monkeypatch.setattr(
        lc.httpx, "post",
        lambda *a, **k: _fake_response(200, {"content": [{"type": "text", "text": text}]}),
    )
    assert LLMClient().chat_json("extract") == {"diet": "veg", "budget": 150}
