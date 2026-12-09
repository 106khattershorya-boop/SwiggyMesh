"""Tests for M10 — cross-sell suggestions.

Covers:
    - GET /suggestions/{circle_id} returns 2 cards (instamart + dineout)
    - instamart card is priced, dineout card price is null
    - cards are deterministic per circle (same circle → same cards)
    - the dineout subtitle mentions the circle's hostel
    - 404 for unknown circle
    - time-of-day bucketing picks a relevant snack category
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import app
from app.models.schemas import CircleCreate
from app.services.suggestions import SuggestionGenerator, _time_bucket
from app.store.memory import get_store
from app.tools import mcp_client as mc
from app.tools.mcp_client import reset_seed_state

client = TestClient(app)


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    get_store().reset()
    reset_seed_state()
    monkeypatch.setenv("MCP_MODE", "seed")
    get_settings.cache_clear()
    mc._client = None
    yield
    get_store().reset()
    reset_seed_state()
    get_settings.cache_clear()
    mc._client = None


def _make_circle(hostel="H1"):
    return get_store().create_circle(CircleCreate(name=f"{hostel} Late", hostel=hostel))


# --------------------------------------------------------------------------
# time bucket
# --------------------------------------------------------------------------

def test_time_bucket_partitions_the_day():
    assert _time_bucket(datetime(2026, 12, 9, 23, 0, tzinfo=timezone.utc)) == "late_night"
    assert _time_bucket(datetime(2026, 12, 9, 3, 0, tzinfo=timezone.utc)) == "late_night"
    assert _time_bucket(datetime(2026, 12, 9, 8, 0, tzinfo=timezone.utc)) == "morning"
    assert _time_bucket(datetime(2026, 12, 9, 13, 0, tzinfo=timezone.utc)) == "afternoon"
    assert _time_bucket(datetime(2026, 12, 9, 19, 0, tzinfo=timezone.utc)) == "evening"


# --------------------------------------------------------------------------
# Generator
# --------------------------------------------------------------------------

def test_generator_returns_two_cards_instamart_and_dineout():
    store = get_store()
    c = _make_circle()
    cards = SuggestionGenerator(store).generate(c.circle_id).cards
    assert len(cards) == 2
    kinds = [card.kind for card in cards]
    assert "instamart" in kinds
    assert "dineout" in kinds


def test_instamart_card_is_priced_dineout_is_reservation():
    """instamart = priced impulse buy; dineout = null price (reservation)."""
    store = get_store()
    c = _make_circle()
    cards = {card.kind: card for card in SuggestionGenerator(store).generate(c.circle_id).cards}
    assert cards["instamart"].price is not None
    assert cards["instamart"].price > 0
    assert cards["dineout"].price is None


def test_cards_deterministic_per_circle():
    """Same circle + same time → same cards (reproducible demo)."""
    store = get_store()
    c = _make_circle()
    now = datetime(2026, 12, 9, 23, 0, tzinfo=timezone.utc)
    gen = SuggestionGenerator(store)
    s1 = gen.generate(c.circle_id, now=now)
    s2 = gen.generate(c.circle_id, now=now)
    assert [card.title for card in s1.cards] == [card.title for card in s2.cards]


def test_dineout_subtitle_mentions_hostel():
    """The dineout card is personalised to the circle's hostel."""
    store = get_store()
    c = _make_circle("H2")
    cards = {card.kind: card for card in SuggestionGenerator(store).generate(c.circle_id).cards}
    assert "H2" in cards["dineout"].subtitle


def test_different_circles_can_get_different_snacks():
    """Two circles at the same time may get different snacks (hash-based pick)."""
    store = get_store()
    c1 = _make_circle("H1")
    c2 = _make_circle("H2")
    now = datetime(2026, 12, 9, 23, 0, tzinfo=timezone.utc)
    gen = SuggestionGenerator(store)
    s1 = gen.generate(c1.circle_id, now=now)
    s2 = gen.generate(c2.circle_id, now=now)
    instamart1 = next(c for c in s1.cards if c.kind == "instamart")
    instamart2 = next(c for c in s2.cards if c.kind == "instamart")
    # They MIGHT be the same (hash collision), but at least the generator
    # doesn't crash on different circles. Assert structure, not inequality.
    assert instamart1.price > 0
    assert instamart2.price > 0


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------

def test_http_suggestions_happy_path():
    c = _make_circle()
    r = client.get(f"/suggestions/{c.circle_id}")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["circle_id"] == c.circle_id
    assert len(body["cards"]) == 2
    kinds = [card["kind"] for card in body["cards"]]
    assert set(kinds) == {"instamart", "dineout"}


def test_http_suggestions_unknown_circle_404():
    r = client.get("/suggestions/no_such_circle")
    assert r.status_code == 404


def test_http_suggestions_no_longer_501():
    """M10 killed the last 501 stub — /suggestions is now real."""
    c = _make_circle()
    r = client.get(f"/suggestions/{c.circle_id}")
    assert r.status_code != 501
