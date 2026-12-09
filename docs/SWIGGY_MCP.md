# Swiggy MCP integration reference

Single source of truth for how the backend talks to Swiggy. Built from the
official Swiggy Builders Club docs (https://mcp.swiggy.com/builders/docs/),
captured here so future milestones don't re-derive it.

**Last verified against docs:** 2026-12-08.

---

## TL;DR for going live

Swiggy publishes **four independent MCP servers** over Streamable HTTP.
Anyone can build against them — OAuth 2.1 + PKCE, self-serve via Dynamic
Client Registration, no invite. For the prototype we only need the **Food**
server (the 20-tool restaurant/menu/order pipeline). Instamart and Dineout
are wired for the cross-sell milestone (M10).

To flip the prototype from `seed` to `live`: set `MCP_MODE=live` and the five
`SWIGGY_*` env vars (below). One env var, zero code changes.

---

## The four servers

| Server   | URL                             | Tools | Used in prototype           |
| -------- | ------------------------------- | ----- | --------------------------- |
| Food     | `https://mcp.swiggy.com/food`   | 20    | Yes — entire hero journey   |
| Instamart| `https://mcp.swiggy.com/im`     | 16    | M10 cross-sell (snacks card)|
| Dineout  | `https://mcp.swiggy.com/dineout`| 11    | M10 cross-sell (outing card)|
| Scenes   | `https://mcp.swiggy.com/scenes` | 15    | No (events — out of scope)  |

> "Each server is independent. They don't share carts, orders, or sessions."
> — official docs. A pooled order is ONE Food-server cart, not N carts.

---

## Transport

**Streamable HTTP**, one URL per server. Plain URL — no `/sse` or `/mcp`
suffix. `pip install mcp` (Anthropic official SDK, 1.x).

```python
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

async with streamablehttp_client(
    "https://mcp.swiggy.com/food", headers=headers
) as (read, write, _):
    async with ClientSession(read, write) as session:
        await session.initialize()
        tools = await session.list_tools()
        result = await session.call_tool("search_restaurants", {...})
        data = result.structured_content  # primary payload
```

Read `result.structured_content` first (snake_case in Python; wire field is
`structuredContent`). Fall back to `json.loads(result.content[0].text)`.

---

## Auth — OAuth 2.1 with PKCE

No API key. No client secret. PKCE replaces the secret.

**Endpoints:**

| Endpoint                                                  | Purpose              |
| --------------------------------------------------------- | -------------------- |
| `https://mcp.swiggy.com/auth/authorize`                   | Start flow, consent  |
| `https://mcp.swiggy.com/auth/token`                       | Code→token, refresh  |
| `https://mcp.swiggy.com/auth/logout`                      | Revoke session       |
| `https://mcp.swiggy.com/.well-known/oauth-authorization-server` | RFC 8414 metadata |
| `https://mcp.swiggy.com/.well-known/oauth-protected-resource`  | RFC 9728 metadata |

**Flow:**

1. `POST /auth/register` (Dynamic Client Registration, RFC 7591) — returns
   `client_id` automatically. Frameworks call this transparently.
2. Generate PKCE verifier + S256 challenge.
3. Redirect user to `/auth/authorize?response_type=code&client_id=<id>&redirect_uri=<cb>&code_challenge=<ch>&code_challenge_method=S256&state=<csrf>&scope=mcp:tools`.
4. User authenticates with **phone + OTP in browser** (UI only — not callable).
5. Swiggy 302s to `redirect_uri` with an authorization code (120s, single-use).
6. `POST /auth/token` with `{grant_type: authorization_code, code, code_verifier, redirect_uri}`.
7. Swiggy returns `{access_token, refresh_token, expires_in: 432000}`.
8. Call MCP tools with `Authorization: Bearer <access_token>`.

**Token lifecycle:**

- Access token: **5 days** (`expires_in: 432000`)
- Refreshed token: **30 days** from each refresh
- User session: 30 days sliding idle
- Refresh **rotates** — each refresh returns a new `refresh_token`; persist
  the latest, discard the old.
- Proactively refresh ≤60s before expiry.

**Reauth-on-401 pattern** (bake into every tool call):

```python
async def call_with_reauth(fn):
    try:
        return await fn()
    except AuthError:  # 401 or JSON-RPC -32001
        try:
            await refresh_session()
        except RefreshFailed:
            await re_authenticate()
        return await fn()
```

**Error codes:**

| Symptom | Cause | Fix |
| --- | --- | --- |
| 401 every call | No/invalid session | Re-run authorization |
| 401 after time | Token expired | Refresh; re-auth only if refresh fails |
| 419 | Session revoked | Full re-auth |
| 403 | Scope too narrow | Re-auth with broader scope |
| JSON-RPC `-32001` | Auth failure at transport | Same as 401 |
| refresh `invalid_grant` | Refresh token expired/revoked | Re-auth, don't retry |

**Custom redirect URIs:** Pre-allowlisted for known MCP clients
(`cursor://`, `claude://`, etc.). For your own callback URL, email
builders@swiggy.in. Localhost is exempt from HTTPS requirement.

---

## The canonical 7-tool Food journey

Our agent walks exactly this pipeline. Each step feeds the next.

```
get_addresses
     ↓
search_restaurants → get_restaurant_menu
                          ↓
                   update_food_cart ← fetch_food_coupons
                          ↓                ↓
                   get_food_cart ← apply_food_coupon
                          ↓
                   place_food_order
                          ↓
                   track_food_order
```

### 1. `get_addresses` — args: `{}`

Returns `{addresses, resolution}`. Each address has `id`, `addressLine`,
`addressCategory` (Home, Work, …). `resolution.defaultAddressId` is the
server's suggested default.

**Selection:** `resolution.defaultAddressId` → first Home-category address
→ `addresses[0]`. If none, walk the user through `create_address`
(coordinates optional — server geocodes from `addressLine`).

### 2. `search_restaurants` — args: `{addressId, query}`

Returns `{restaurants}`. Each has `id`, `name`, `availabilityStatus`,
distance, rating.

**Critical filter:** only recommend restaurants where
`availabilityStatus === "OPEN"`. Sort by distance + rating; always surface
distance for far picks.

### 3. `get_restaurant_menu` — args: `{addressId, restaurantId}`

Returns menu with `categories`. Categories are **either** flat (`{items}`)
**or** nested (`{subcategories: [{items}]}`). Flatten with
`flatMap(c => c.items ?? c.subcategories.flatMap(s => s.items))`.
Each item has `id`, `inStock` (boolean). Paginated by category
(`hasMore`, `page`).

Separate tool `search_menu` exists for keyword search within/across
restaurants.

### 4. `update_food_cart` — args:
`{addressId, restaurantId, restaurantName, cartItems: [{menu_item_id, quantity}]}`

Cart is tied to a **single restaurant**. Changing restaurant **flushes the
cart** automatically. Use `flush_food_cart` explicitly when starting over.
Items reference `menu_item_id` from step 3.

### 5. Coupons (optional)

**`fetch_food_coupons`** — args: `{restaurantId, addressId}`. Returns
`{coupon_sections}`, each with `coupons`. Each coupon has `applicable`
(boolean) and `id`. The `id` **IS** the coupon code. Already filtered to
COD-valid coupons on this path.

**`apply_food_coupon`** — args: `{couponCode, addressId}`. Pass the coupon's
`id` as `couponCode`.

### 6. `get_food_cart` then `place_food_order`

**`get_food_cart`** — args: `{addressId, restaurantName}`. Returns cart with
`data.pricing.to_pay`.

**Hard ₹1000 cap** on Builders Club orders — if `to_pay > 1000`, abort and
ask the user to reduce.

**`place_food_order`** — args: `{addressId, paymentMethod: "Cash"}`.
`"Cash"` = COD. Returns `{orderId}`. **NOT idempotent** — on 5xx, call
`get_food_orders` to check whether it actually placed before retrying.
Must surface cart + total and get user confirmation before calling.

### 7. `track_food_order` — args: `{orderId}`

Returns `{orders}` where `orders[0].orderStatus` and `orders[0].etaText`.
**Poll no faster than every 10 seconds** — delivery-partner ETA updates
arrive at that cadence.

---

## Cart identity — the key architectural insight

**There is no client-side cart ID.** The cart lives server-side on Swiggy,
addressed by the combination of `addressId` + `restaurantName` (and
implicitly `restaurantId`). Every cart operation — `update_food_cart`,
`get_food_cart`, `apply_food_coupon`, `place_food_order` — carries
`addressId`.

**Implication for pooling:** each member's order would normally be
addressed by their own `addressId`. For a pooled order, ONE `addressId`
(the hostel gate point) anchors the order, and `assigned_to` in our
`Proposal` model maps members to cart line items. Our `Pool` model
should carry the anchor `address_id`.

---

## `.env` for live mode

```bash
MCP_MODE=live
SWIGGY_FOOD_URL=https://mcp.swiggy.com/food
SWIGGY_INSTAMART_URL=https://mcp.swiggy.com/im
SWIGGY_DINEOUT_URL=https://mcp.swiggy.com/dineout
SWIGGY_CLIENT_ID=<from DCR, auto-discoverable>
SWIGGY_REDIRECT_URI=http://localhost:8000/auth/callback
SWIGGY_ACCESS_TOKEN=<from OAuth flow, secure storage>
SWIGGY_REFRESH_TOKEN=<rotates on each refresh, secure storage>
SWIGGY_TOKEN_EXPIRES_AT=<epoch, proactively refresh ≤60s before>
```

Access + refresh tokens: memory / keychain / vault — never plaintext on disk.

---

## The mcp_client.py interface (for M5)

Built to mirror Swiggy's actual tools. Every method routes on
`settings.mcp_mode`: `live` → real MCP call, `seed` → local JSON,
`mock` → canned response.

```python
class SwiggyMCPClient:
    async def get_addresses(self) -> dict
    async def search_restaurants(self, address_id: str, query: str) -> dict
    async def get_restaurant_menu(self, address_id: str, restaurant_id: str) -> dict
    async def update_food_cart(self, address_id, restaurant_id, restaurant_name, cart_items) -> dict
    async def fetch_food_coupons(self, restaurant_id, address_id) -> dict
    async def apply_food_coupon(self, coupon_code, address_id) -> dict
    async def get_food_cart(self, address_id, restaurant_name) -> dict
    async def place_food_order(self, address_id, payment_method="Cash") -> dict
    async def track_food_order(self, order_id) -> dict
```

`seed` mode returns the same shapes from `data/seed/*.json`. `live` mode
runs the `streamablehttp_client` block above with the `call_with_reauth`
wrapper.

---

## Source docs (all fetched 2026-12-08)

- https://mcp.swiggy.com/builders/llms.txt — 107-doc machine-readable index
- https://mcp.swiggy.com/builders/docs/start/what-is-swiggy-mcp/ — overview, four servers
- https://mcp.swiggy.com/builders/docs/start/authenticate/ — OAuth 2.1 + PKCE flow
- https://mcp.swiggy.com/builders/docs/build/connect-with-mcp-sdk/ — Python SDK connection
- https://mcp.swiggy.com/builders/docs/build/recipes/order-food/ — canonical 7-tool journey
- https://mcp.swiggy.com/builders/docs/reference/food/ — all 20 Food tools

Apply for production access (whitelist, faster rate limits):
https://mcp.swiggy.com/builders/access/ — staging is self-serve.
