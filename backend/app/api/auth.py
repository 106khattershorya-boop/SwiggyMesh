"""Swiggy OAuth callback + dev cart-bootstrap routes.

Two concerns:

1. **/auth/callback** — the redirect URI Swiggy redirects to after the
   phone+OTP browser flow. Exchanges the code for tokens and persists them.
   Used only when ``MCP_MODE=live``. The login itself is started from the
   CLI: ``python -m app.tools.swiggy_auth login``.

2. **/dev/cart** — a dev-only helper that builds a seed-mode cart for a
   circle so the order place/track flow is testable without the agent (M7)
   wired yet. Disabled in production (always returns 404 when
   ``DEMO_MODE=false`` AND a ``SWIGGY_DISABLE_DEV=1`` env is set).
"""
from __future__ import annotations

import os
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse

from app.api.errors import bad_request
from app.store.memory import MemoryStore, get_store
from app.tools.mcp_client import SwiggyMCPClient, SwiggyMCPError, get_mcp_client
from app.tools.swiggy_auth import AuthError, SwiggyAuth

router = APIRouter()


# --------------------------------------------------------------------------
# OAuth callback — /auth/callback?code=...&state=...
# --------------------------------------------------------------------------

@router.get("/auth/callback", tags=["auth"])
async def auth_callback(
    code: str = Query(...),
    state: str = Query(...),
    code_verifier: str = Query(..., description="PKCE verifier from the login CLI"),
):
    """Exchange the Swiggy auth code for tokens and persist them.

    In a normal OAuth flow the verifier is held server-side across the
    redirect. For this prototype the login CLI passes it back as a query
    param — fine for local dev, never expose this endpoint publicly.
    """
    try:
        auth = SwiggyAuth()
        record = auth.exchange_code(code, code_verifier)
        auth.store.save(record)
    except AuthError as e:
        raise bad_request("auth_failed", str(e))
    return {"status": "ok", "expires_at": record.expires_at, "client_id": record.client_id}


# --------------------------------------------------------------------------
# Dev-only cart bootstrap — /dev/cart
# --------------------------------------------------------------------------

def _dev_enabled() -> bool:
    """Dev endpoints are on unless SWIGGY_DISABLE_DEV=1 is set."""
    return os.environ.get("SWIGGY_DISABLE_DEV", "0") != "1"


@router.post("/dev/cart", tags=["dev"], response_model=dict)
async def dev_build_cart(
    body: Dict,
    store: MemoryStore = Depends(get_store),
    mcp: SwiggyMCPClient = Depends(get_mcp_client),
) -> dict:
    """Build a seed-mode cart for a circle. Dev only.

    Body::

        {
          "circle_id": "c_xxx",
          "restaurant_id": "r1",
          "items": [{"menu_item_id": "r1_i1", "quantity": 2}]
        }

    Resolves the delivery address from the circle's hostel, looks up the
    restaurant name, then calls ``update_food_cart`` on the MCP client.
    """
    if not _dev_enabled():
        from app.api.errors import not_found
        raise not_found("endpoint", "/dev/cart")

    circle_id = body.get("circle_id")
    restaurant_id = body.get("restaurant_id")
    items = body.get("items", [])
    if not circle_id or not restaurant_id:
        raise bad_request("bad_body", "circle_id and restaurant_id are required.")

    circle = store.get_circle(circle_id)
    if circle is None:
        from app.api.errors import not_found
        raise not_found("circle", circle_id)

    # Resolve address + restaurant name
    try:
        addresses = await mcp.get_addresses()
        addr_id = addresses["resolution"]["defaultAddressId"]
    except (KeyError, IndexError):
        raise bad_request("no_address", "Could not resolve a delivery address.")

    # Look up the restaurant name from seed data (or the live search result)
    try:
        menu = await mcp.get_restaurant_menu(addr_id, restaurant_id)
        restaurant_name = menu.get("restaurantName", restaurant_id)
    except SwiggyMCPError:
        restaurant_name = restaurant_id

    cart = await mcp.update_food_cart(addr_id, restaurant_id, restaurant_name, items)
    return {"address_id": addr_id, "cart": cart}
