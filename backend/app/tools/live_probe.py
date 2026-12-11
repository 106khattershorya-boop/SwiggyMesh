"""Read-only probe of the REAL Swiggy Food MCP — places no order, edits no cart.

    python -m app.tools.live_probe

Needs MCP_MODE=live and a token (python -m app.tools.swiggy_auth login).
Prints what the live API returns (addresses: field names only; restaurants and
menus: trimmed public data) and checks it against what the proposal solver
expects (id, name, price, isVeg, prep time). Paste the output to get the
normalisation fixed if anything is flagged.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys

os.environ.setdefault("MCP_MODE", "live")

from app.config import get_settings  # noqa: E402
from app.tools.mcp_client import get_mcp_client  # noqa: E402


def _shape(x, depth=0):
    """Structure only (types), so no personal address/phone leaks into the paste."""
    if isinstance(x, dict):
        return {k: _shape(v, depth + 1) for k, v in x.items()} if depth < 4 else "{...}"
    if isinstance(x, list):
        return [_shape(x[0], depth + 1), f"... {len(x)} items"] if x else []
    return type(x).__name__


def _trim(x, n=3, depth=0):
    if isinstance(x, dict):
        return {k: _trim(v, n, depth + 1) for k, v in list(x.items())[:20]}
    if isinstance(x, list):
        return [_trim(v, n, depth + 1) for v in x[:n]]
    if isinstance(x, str) and len(x) > 80:
        return x[:77] + "..."
    return x


async def main() -> int:
    s = get_settings()
    if s.mcp_mode != "live":
        print(f"MCP_MODE is '{s.mcp_mode}', not 'live'. Set MCP_MODE=live in .env first.")
        return 1
    mcp = get_mcp_client()
    problems: list[str] = []

    print("== 1. get_addresses (structure only) ==")
    try:
        addrs = await mcp.get_addresses()
    except Exception as e:  # noqa: BLE001
        print(f"FAILED: {e}\nDid you run `python -m app.tools.swiggy_auth login`?")
        return 2
    print(json.dumps(_shape(addrs), indent=2))
    addr_id = addrs.get("resolution", {}).get("defaultAddressId", "")
    if not addr_id:
        problems.append("get_addresses has no resolution.defaultAddressId — the app can't pick a delivery address")

    print("\n== 2. search_restaurants ==")
    try:
        found = await mcp.search_restaurants(addr_id, "")
    except Exception as e:  # noqa: BLE001
        print(f"FAILED: {e}")
        return 3
    rs = found.get("restaurants", [])
    print(f"{len(rs)} restaurants. First one (trimmed):")
    print(json.dumps(_trim(rs[:1]), indent=2, ensure_ascii=False))
    for key in ("id", "name", "isVeg", "priceForTwo", "prepTimeMin"):
        if rs and key not in rs[0]:
            problems.append(f"restaurant has no '{key}' (solver falls back to a default)")

    print("\n== 3. get_restaurant_menu (first restaurant) ==")
    if rs:
        try:
            menu = await mcp.get_restaurant_menu(addr_id, rs[0]["id"])
            print(json.dumps(_trim(menu, n=2), indent=2, ensure_ascii=False))
            items = [i for c in menu.get("categories", []) for i in c.get("items", [])]
            if not items:
                problems.append("menu has no categories[].items[] — proposal solver would skip this restaurant")
            for key in ("id", "name", "price", "isVeg"):
                if items and key not in items[0]:
                    problems.append(f"menu item has no '{key}'")
        except Exception as e:  # noqa: BLE001
            problems.append(f"get_restaurant_menu failed: {e}")

    print("\n== Result ==")
    if problems:
        print("Needs attention:")
        for p in problems:
            print(" -", p)
    else:
        print("Response shapes match what the solver expects.")
    print("\nNo order was placed. (Placing is also blocked unless SWIGGY_ALLOW_LIVE_ORDERS=true.)")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
