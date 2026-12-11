"""Menu endpoint and the never-expiring demo clock."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import app
from app.services.demo_seed import DEMO_CIRCLE_ID, seed_demo_state
from app.store.memory import get_store
from app.tools.mcp_client import reset_seed_state


@pytest.fixture()
def client():
    get_store().reset(); reset_seed_state(); seed_demo_state()
    yield TestClient(app)
    get_store().reset(); reset_seed_state()


def test_menu_endpoint_returns_items_with_diet(client):
    prop = client.post(f"/circles/{DEMO_CIRCLE_ID}/propose").json()
    m = client.get(f"/restaurants/{prop['restaurant_id']}/menu").json()
    assert m["name"] == prop["restaurant"] and m["eta_min"] == prop["eta_min"]
    assert m["items"] and {"item_id", "name", "price", "diet"} <= set(m["items"][0])
    assert all(i["price"] > 0 for i in m["items"])


def test_menu_of_the_alternative_works_and_unknown_is_404(client):
    prop = client.post(f"/circles/{DEMO_CIRCLE_ID}/propose").json()
    alt = client.get(f"/restaurants/{prop['alternative']['restaurant_id']}/menu")
    assert alt.status_code == 200 and alt.json()["name"] == prop["alternative"]["restaurant"]
    assert client.get("/restaurants/nope/menu").status_code == 404


def test_status_carries_server_time(client):
    st = client.get(f"/circles/{DEMO_CIRCLE_ID}/status").json()
    assert st["server_time"]


def test_demo_mode_clock_is_relative_to_now_and_never_closes(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "true"); get_settings.cache_clear()
    get_store().reset(); seed_demo_state()
    c = TestClient(app)
    st = c.get(f"/circles/{DEMO_CIRCLE_ID}/status").json()
    closes = datetime.fromisoformat(st["window_closes_at"])
    now = datetime.fromisoformat(st["server_time"])
    left = (closes - now).total_seconds()
    assert 11 * 60 < left < 14 * 60          # about 12:30 left at (re)start
    assert st["is_open"] is True
    # even long after the window, demo mode keeps it open
    rec = get_store().get_circle(DEMO_CIRCLE_ID)
    assert rec.is_open(datetime(2030, 1, 1, tzinfo=timezone.utc)) is True
    get_store().reset()
