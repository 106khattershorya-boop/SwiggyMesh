"""Unified Swiggy MCP client.

One interface, three backends, switched by ``MCP_MODE``:

    seed  → read local JSON from data/seed/ + contract/mocks/ (default; the
            prototype ships here; deterministic, offline, no Swiggy account)
    mock  → return canned contract/mocks/*.json verbatim (contract conformance)
    live  → call the real Swiggy MCP servers over Streamable HTTP with OAuth
            (set MCP_MODE=live after running `python -m app.tools.swiggy_auth login`)

The 9 public methods mirror Swiggy's actual Food-tool names exactly, so the
LangGraph agent (M7) and the order routes (M9) call the same names whether
the backend is live or simulated. The return shapes are normalized to what
the agent expects; see docs/SWIGGY_MCP.md for the upstream contract.

Reference: https://mcp.swiggy.com/builders/docs/build/recipes/order-food/
"""
from __future__ import annotations

import json
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.config import get_settings
from app.tools.swiggy_auth import AuthError, SwiggyAuth

# --------------------------------------------------------------------------
# Paths
# --------------------------------------------------------------------------

# backend/app/tools/mcp_client.py  →  backend/data/seed/
_SEED_DIR = Path(__file__).resolve().parents[2] / "data" / "seed"
# backend/app/tools/mcp_client.py  →  contract/mocks/  (root is parents[3])
_MOCKS_DIR = Path(__file__).resolve().parents[3] / "contract" / "mocks"


# --------------------------------------------------------------------------
# Cart state (seed mode only — live mode keeps the cart server-side on Swiggy)
# --------------------------------------------------------------------------

# In live mode there is NO client-side cart id: the cart lives on Swiggy
# addressed by (addressId, restaurantName). In seed mode we mirror that
# addressing scheme with a local dict keyed on (addressId, restaurantName).
_SEED_CARTS: Dict[str, Dict[str, Any]] = {}
_SEED_ORDERS: Dict[str, Dict[str, Any]] = {}


def _seed_cart_key(address_id: str, restaurant_name: str) -> str:
    return f"{address_id}::{restaurant_name}"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# --------------------------------------------------------------------------
# The client
# --------------------------------------------------------------------------

class SwiggyMCPError(Exception):
    """Raised by the live branch for transport/auth/tool failures."""


class SwiggyMCPClient:
    """Unified client. Construct once per request (or per app lifetime).

    Every method is async (live mode is async; seed/mock are sync but wrapped
    so the caller doesn't branch). Returns plain dicts shaped to match the
    upstream MCP tool's ``structuredContent``.
    """

    def __init__(self) -> None:
        self.settings = get_settings()
        self.mode = self.settings.mcp_mode
        self._auth: Optional[SwiggyAuth] = None

    # -- mode helpers -----------------------------------------------------

    @property
    def is_live(self) -> bool:
        return self.mode == "live"

    @property
    def mode_label(self) -> str:
        """'live' or 'simulated' — used in agent step footers (comp rule)."""
        return "live" if self.is_live else "simulated"

    # ==================================================================
    # Public tool methods — 9 methods mirroring Swiggy's Food tools.
    # Each dispatches to _live / _seed / _mock.
    # ==================================================================

    async def get_addresses(self) -> Dict[str, Any]:
        if self.is_live:
            return await self._live_call("get_addresses", {})
        if self.mode == "mock":
            return self._mock("orders_track")  # no dedicated addresses mock
        return self._seed_get_addresses()

    async def search_restaurants(self, address_id: str, query: str) -> Dict[str, Any]:
        if self.is_live:
            return await self._live_call("search_restaurants", {"addressId": address_id, "query": query})
        if self.mode == "mock":
            return self._mock("orders_track")
        return self._seed_search_restaurants(query)

    async def get_restaurant_menu(self, address_id: str, restaurant_id: str) -> Dict[str, Any]:
        if self.is_live:
            return await self._live_call("get_restaurant_menu", {"addressId": address_id, "restaurantId": restaurant_id})
        if self.mode == "mock":
            return self._mock("orders_track")
        return self._seed_get_restaurant_menu(restaurant_id)

    async def update_food_cart(
        self,
        address_id: str,
        restaurant_id: str,
        restaurant_name: str,
        cart_items: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """cart_items: [{menu_item_id, quantity}]. Returns the updated cart."""
        if self.is_live:
            return await self._live_call("update_food_cart", {
                "addressId": address_id,
                "restaurantId": restaurant_id,
                "restaurantName": restaurant_name,
                "cartItems": cart_items,
            })
        return self._seed_update_food_cart(address_id, restaurant_id, restaurant_name, cart_items)

    async def get_food_cart(self, address_id: str, restaurant_name: str) -> Dict[str, Any]:
        if self.is_live:
            return await self._live_call("get_food_cart", {"addressId": address_id, "restaurantName": restaurant_name})
        return self._seed_get_food_cart(address_id, restaurant_name)

    async def place_food_order(self, address_id: str, payment_method: str = "Cash") -> Dict[str, Any]:
        """Place the order. NOT idempotent in live mode — on 5xx, check
        get_food_orders before retrying. Returns {orderId} live, {order_id, mode} seed."""
        if self.is_live:
            return await self._live_call("place_food_order", {"addressId": address_id, "paymentMethod": payment_method})
        return self._seed_place_food_order(address_id, payment_method)

    async def track_food_order(self, order_id: str) -> Dict[str, Any]:
        if self.is_live:
            return await self._live_call("track_food_order", {"orderId": order_id})
        if self.mode == "mock":
            return self._mock("orders_track")
        return self._seed_track_food_order(order_id)

    async def fetch_food_coupons(self, restaurant_id: str, address_id: str) -> Dict[str, Any]:
        if self.is_live:
            return await self._live_call("fetch_food_coupons", {"restaurantId": restaurant_id, "addressId": address_id})
        return self._seed_fetch_food_coupons(restaurant_id)

    async def apply_food_coupon(self, coupon_code: str, address_id: str) -> Dict[str, Any]:
        if self.is_live:
            return await self._live_call("apply_food_coupon", {"couponCode": coupon_code, "addressId": address_id})
        return self._seed_apply_food_coupon(coupon_code, address_id)

    # ==================================================================
    # LIVE branch — Streamable HTTP + OAuth Bearer + reauth-on-401
    # ==================================================================

    async def _live_call(self, tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        """Call the real Swiggy MCP Food server.

        Wraps every call in the reauth-on-401 pattern from the auth docs:
        try → on 401/-32001, refresh once → retry once → surface error.
        """
        try:
            from mcp import ClientSession
            from mcp.client.streamable_http import streamable_http_client
        except ImportError as e:
            raise SwiggyMCPError(
                "Live mode requires the `mcp` package. Run `pip install mcp`."
            ) from e

        token = self._get_token()  # raises AuthError if not logged in
        headers = {"Authorization": f"Bearer {token}"}
        url = self.settings.swiggy_food_url

        try:
            return await self._do_live_call(streamable_http_client, ClientSession, url, headers, tool_name, arguments)
        except _ReauthNeeded:
            # refresh and retry exactly once
            token = self._refresh_token()
            headers = {"Authorization": f"Bearer {token}"}
            try:
                return await self._do_live_call(streamable_http_client, ClientSession, url, headers, tool_name, arguments)
            except _ReauthNeeded as e:
                raise SwiggyMCPError(
                    "Swiggy rejected the token after refresh. Re-run "
                    "`python -m app.tools.swiggy_auth login`."
                ) from e

    async def _do_live_call(self, transport_cls, session_cls, url, headers, tool_name, arguments):
        """One MCP call. Raises _ReauthNeeded on 401 / -32001."""
        import asyncio
        async with transport_cls(url, headers=headers, timeout=self.settings.swiggy_request_timeout) as (read, write, _):
            async with session_cls(read, write) as session:
                await session.initialize()
                result = await session.call_tool(tool_name, arguments)
                # Primary payload is structuredContent; fall back to content[0].text
                sc = getattr(result, "structured_content", None)
                if sc:
                    return sc
                if result.content:
                    first = result.content[0]
                    text = getattr(first, "text", None)
                    if text:
                        try:
                            return json.loads(text)
                        except json.JSONDecodeError:
                            return {"_raw": text}
                # Some tools return content with isError=True
                if getattr(result, "is_error", False):
                    # Detect auth errors that need a refresh
                    err_text = ""
                    if result.content:
                        err_text = getattr(result.content[0], "text", "") or ""
                    if "401" in err_text or "-32001" in err_text or "unauthorized" in err_text.lower():
                        raise _ReauthNeeded(err_text)
                    raise SwiggyMCPError(f"Swiggy tool {tool_name} returned an error: {err_text}")
                return {}

    def _get_token(self) -> str:
        if self._auth is None:
            self._auth = SwiggyAuth()
        return self._auth.get_access_token()  # raises AuthError if none

    def _refresh_token(self) -> str:
        if self._auth is None:
            self._auth = SwiggyAuth()
        record = self._auth.store.load()
        if record is None:
            raise SwiggyMCPError("No stored token to refresh. Run login first.")
        new = self._auth.refresh(record)  # raises AuthError if refresh dead
        return new.access_token

    # ==================================================================
    # SEED branch — local JSON, mirrors Swiggy's return shapes
    # ==================================================================

    def _load_seed(self, name: str) -> Any:
        path = _SEED_DIR / f"{name}.json"
        return json.loads(path.read_text(encoding="utf-8"))

    def _seed_get_addresses(self) -> Dict[str, Any]:
        """Return the hostel gate points as Swiggy-shaped addresses."""
        data = self._load_seed("hostels")
        addresses = []
        default_id = ""
        for h in data["hostels"]:
            aid = f"addr_{h['hostel_id']}_gate"
            addresses.append({
                "id": aid,
                "addressLine": f"{h['name']}, {h['gate_point']}, {h['campus']}",
                "addressCategory": "Hostel",
                "hostel_id": h["hostel_id"],
                "gate_point": h["gate_point"],
            })
            if not default_id:
                default_id = aid
        return {
            "addresses": addresses,
            "resolution": {"defaultAddressId": default_id},
        }

    def _seed_search_restaurants(self, query: str) -> Dict[str, Any]:
        """Filter seed restaurants by query against name/cuisine/tags.
        All seed restaurants are OPEN (availabilityStatus)."""
        data = self._load_seed("restaurants")
        q = (query or "").lower().strip()
        restaurants = []
        for r in data["restaurants"]:
            hay = f"{r['name']} {r['cuisine']} {' '.join(r.get('tags', []))}".lower()
            if not q or any(term in hay for term in q.split()):
                restaurants.append({
                    "id": r["restaurant_id"],
                    "name": r["name"],
                    "availabilityStatus": "OPEN",
                    "cuisine": r["cuisine"],
                    "isVeg": r["is_veg"],
                    "priceForTwo": r["price_for_two"],
                    "rating": r["rating"],
                    "prepTimeMin": r["prep_time_min"],
                    "area": r["area"],
                    "menuId": r["menu_id"],
                })
        return {"restaurants": restaurants}

    def _seed_get_restaurant_menu(self, restaurant_id: str) -> Dict[str, Any]:
        """Return the menu for one restaurant, Swiggy-shaped (categories).

        Our seed menus.json is a dict keyed by menu_id, each value a flat
        {restaurant_id, restaurant_name, items: [...]} with no categories.
        We wrap the flat items list into a single 'All items' category so the
        return shape matches Swiggy's get_restaurant_menu.
        """
        rest_data = self._load_seed("restaurants")
        rest = next((r for r in rest_data["restaurants"] if r["restaurant_id"] == restaurant_id), None)
        if rest is None:
            raise SwiggyMCPError(f"Unknown restaurant '{restaurant_id}' in seed data.")
        menus = self._load_seed("menus")["menus"]
        menu = menus.get(rest["menu_id"])
        if menu is None:
            raise SwiggyMCPError(f"No menu for restaurant '{restaurant_id}'.")
        items = [{
            "id": it["item_id"],
            "name": it["name"],
            "price": it["price"],
            "isVeg": it.get("diet") == "veg",
            "inStock": it.get("in_stock", True),
            "prepTimeMin": it.get("prep_time_min"),
            "description": it.get("description", ""),
        } for it in menu["items"]]
        return {
            "restaurantId": restaurant_id,
            "restaurantName": rest["name"],
            "categories": [{"name": "All items", "items": items, "hasMore": False}],
        }

    def _seed_update_food_cart(
        self, address_id, restaurant_id, restaurant_name, cart_items
    ) -> Dict[str, Any]:
        """Build/update the local cart keyed on (addressId, restaurantName).

        Mirrors Swiggy: cart is single-restaurant; changing restaurant flushes.
        """
        rest_data = self._load_seed("restaurants")
        rest = next((r for r in rest_data["restaurants"] if r["restaurant_id"] == restaurant_id), None)
        if rest is None:
            raise SwiggyMCPError(f"Unknown restaurant '{restaurant_id}'.")
        menus = self._load_seed("menus")["menus"]
        menu = menus.get(rest["menu_id"])
        if menu is None:
            raise SwiggyMCPError(f"No menu for restaurant '{restaurant_id}'.")
        price_map: Dict[str, tuple] = {}
        for it in menu["items"]:
            price_map[it["item_id"]] = (it["name"], it["price"])

        key = _seed_cart_key(address_id, restaurant_name)
        existing = _SEED_CARTS.get(key)
        if existing and existing.get("restaurantId") != restaurant_id:
            # Changing restaurant flushes the cart (Swiggy behaviour)
            existing = None

        lines = []
        subtotal = 0
        for ci in cart_items:
            mid = ci["menu_item_id"]
            qty = int(ci.get("quantity", 1))
            if mid not in price_map:
                raise SwiggyMCPError(f"Unknown menu item '{mid}' in cart.")
            name, price = price_map[mid]
            lines.append({
                "menu_item_id": mid,
                "name": name,
                "price": price,
                "quantity": qty,
                "line_total": price * qty,
            })
            subtotal += price * qty

        delivery_fee = 20 if subtotal > 0 else 0
        taxes = round(subtotal * 0.05, 2)  # 5% GST approximation
        to_pay = subtotal + delivery_fee + taxes

        cart = {
            "addressId": address_id,
            "restaurantId": restaurant_id,
            "restaurantName": restaurant_name,
            "items": lines,
            "pricing": {
                "subtotal": subtotal,
                "delivery_fee": delivery_fee,
                "taxes": taxes,
                "to_pay": to_pay,
            },
            "updated_at": _now_iso(),
        }
        _SEED_CARTS[key] = cart
        return cart

    def _seed_get_food_cart(self, address_id: str, restaurant_name: str) -> Dict[str, Any]:
        key = _seed_cart_key(address_id, restaurant_name)
        cart = _SEED_CARTS.get(key)
        if cart is None:
            return {
                "addressId": address_id,
                "restaurantName": restaurant_name,
                "items": [],
                "pricing": {"subtotal": 0, "delivery_fee": 0, "taxes": 0, "to_pay": 0},
                "data": {"pricing": {"to_pay": 0}},  # Swiggy-shaped path
            }
        # Expose the Swiggy-shaped data.pricing.to_pay path too
        cart["data"] = {"pricing": {"to_pay": cart["pricing"]["to_pay"]}}
        return cart

    def _seed_place_food_order(self, address_id: str, payment_method: str) -> Dict[str, Any]:
        """Generate a fake orderId for the most-recent cart at this address."""
        # Find the cart for this address (any restaurant)
        matching = [(k, c) for k, c in _SEED_CARTS.items() if c["addressId"] == address_id]
        if not matching:
            raise SwiggyMCPError("No cart to place. Call update_food_cart first.")
        _, cart = matching[-1]
        order_id = f"ord_{uuid.uuid4().hex[:10]}"
        record = {
            "orderId": order_id,
            "order_id": order_id,  # snake_case for our schema
            "addressId": address_id,
            "restaurantName": cart["restaurantName"],
            "to_pay": cart["pricing"]["to_pay"],
            "paymentMethod": payment_method,
            "placed_at": _now_iso(),
            "placed_ts": time.time(),
            "riderLabel": f"Rider RA-{int(order_id[-3:], 16) % 900 + 100}",
            "mode": "simulated",
            # Seed timeline for track_food_order
            "timeline": [
                {"status": "placed", "at": _now_iso(), "eta_text": "35-45 min"},
            ],
        }
        _SEED_ORDERS[order_id] = record
        return record

    # Simulated delivery progression: one stage every ``seed_track_step_seconds``.
    _SEED_STAGES = [
        ("PLACED", 32),
        ("ACCEPTED", 26),
        ("PREPARING", 18),
        ("PICKED_UP", 8),
        ("DELIVERED", 0),
    ]

    def _seed_track_food_order(self, order_id: str) -> Dict[str, Any]:
        rec = _SEED_ORDERS.get(order_id)
        if rec is None:
            # Unknown order id: render a generic mid-journey state so the
            # tracking screen always has something to show in seed mode.
            return {
                "orders": [{
                    "orderId": order_id,
                    "orderStatus": "PREPARING",
                    "etaText": "18 min",
                    "mode": "simulated",
                }],
            }
        step = max(0.1, float(get_settings().seed_track_step_seconds))
        elapsed = max(0.0, time.time() - rec.get("placed_ts", time.time()))
        idx = min(int(elapsed // step), len(self._SEED_STAGES) - 1)
        status, eta = self._SEED_STAGES[idx]
        return {
            "orders": [{
                "orderId": order_id,
                "orderStatus": status,
                "etaText": f"{eta} min",
                "riderLabel": rec.get("riderLabel") if idx >= 1 else None,
                "gatePoint": rec.get("gatePoint"),
                "mode": "simulated",
            }],
        }

    def _seed_fetch_food_coupons(self, restaurant_id: str) -> Dict[str, Any]:
        """Return a couple of demo coupons (COD-valid, applicable)."""
        return {
            "coupon_sections": [{
                "title": "Available offers",
                "coupons": [
                    {"id": "STUDENT50", "applicable": True, "description": "₹50 off above ₹299"},
                    {"id": "FREESHIP", "applicable": True, "description": "Free delivery above ₹199"},
                ],
            }],
        }

    def _seed_apply_food_coupon(self, coupon_code: str, address_id: str) -> Dict[str, Any]:
        """Apply a coupon to the cart at this address. Returns the updated cart."""
        matching = [(k, c) for k, c in _SEED_CARTS.items() if c["addressId"] == address_id]
        if not matching:
            raise SwiggyMCPError("No cart to apply coupon to.")
        _, cart = matching[-1]
        discount = 50 if coupon_code == "STUDENT50" else 0
        if coupon_code == "FREESHIP":
            cart["pricing"]["delivery_fee"] = 0
        else:
            cart["pricing"]["subtotal"] = max(0, cart["pricing"]["subtotal"] - discount)
        cart["pricing"]["to_pay"] = (
            cart["pricing"]["subtotal"]
            + cart["pricing"]["delivery_fee"]
            + cart["pricing"]["taxes"]
        )
        cart["applied_coupon"] = coupon_code
        return {"applied": True, "couponCode": coupon_code, "cart": cart}

    # ==================================================================
    # MOCK branch — return contract/mocks/*.json verbatim
    # ==================================================================

    def _mock(self, name: str) -> Dict[str, Any]:
        path = _MOCKS_DIR / f"{name}.json"
        if not path.exists():
            raise SwiggyMCPError(f"No mock named '{name}'.")
        return json.loads(path.read_text(encoding="utf-8"))


# --------------------------------------------------------------------------
# Internal signal for the reauth loop (never escapes this module)
# --------------------------------------------------------------------------

class _ReauthNeeded(Exception):
    """Raised inside _do_live_call when a 401 / -32001 is detected."""


# --------------------------------------------------------------------------
# Convenience accessor
# --------------------------------------------------------------------------

_client: Optional[SwiggyMCPClient] = None


def get_mcp_client() -> SwiggyMCPClient:
    """Return a process-wide client. Cheap to share — no connection held
    between calls in live mode (each call opens its own session)."""
    global _client
    if _client is None:
        _client = SwiggyMCPClient()
    return _client


def reset_seed_state() -> None:
    """Clear seed-mode carts and orders. Used by tests for isolation."""
    _SEED_CARTS.clear()
    _SEED_ORDERS.clear()
