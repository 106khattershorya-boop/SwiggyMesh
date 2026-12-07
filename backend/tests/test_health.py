"""Smoke tests for the M1 skeleton — proves the app boots and /health works."""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_ok() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    # mode fields are surfaced so the frontend can label simulated steps
    assert "mcp_mode" in body
    assert "demo_mode" in body


def test_root_points_to_docs() -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert response.json()["docs"] == "/docs"


def test_openapi_is_served() -> None:
    response = client.get("/openapi.json")
    assert response.status_code == 200
    schema = response.json()
    assert schema["info"]["title"] == "Swiggy Circles API"
    assert "/health" in schema["paths"]
