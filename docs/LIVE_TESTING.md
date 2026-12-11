# Testing with the real Swiggy MCP (not seed/mock)

Live mode talks to Swiggy's real servers with your Swiggy account. **Placing an
order is blocked by default** — a real cash-on-delivery order would be created.

## 1. Log in (one time)
From `backend/` with the venv active. **Stop uvicorn first** (login uses port 8000 for the redirect).

```powershell
python -m app.tools.swiggy_auth login     # registers a client_id if you have none, opens the browser
python -m app.tools.swiggy_auth status    # confirms a token is saved
```
Log in with your Swiggy phone number + OTP in the browser. Copy the printed
`client_id` into `.env` as `SWIGGY_CLIENT_ID=`. The token is saved in
`.swiggy_token.json` — never commit it (it is gitignored).

If port 8000 is busy, set `SWIGGY_REDIRECT_URI=http://localhost:8765/callback`, clear `SWIGGY_CLIENT_ID`, and log in again.

## 2. Read-only probe (no cart, no order)
```powershell
# .env: MCP_MODE=live
python -m app.tools.live_probe
```
It lists your addresses (structure only), searches restaurants, loads one menu,
and flags any field the proposal solver expects but the live API does not send.
Send me that output if anything is flagged — the live response shapes have not
been verified against this code.

## 3. Run the app live (browsing + proposals only)
```powershell
# .env: MCP_MODE=live   DEMO_MODE=true   (hero circle is still local data)
uvicorn app.main:app
```
Restaurants and menus now come from Swiggy for your default address. Proposals,
pooling and tracking UI work as before; "Place pooled order" returns
`live_orders_disabled`.

## 4. Optionally place ONE real order
Only with a test address, a minimal cart, and someone ready to cancel it:
`SWIGGY_ALLOW_LIVE_ORDERS=true` in `.env`, restart, place, then cancel in the Swiggy app.
Live mode places one cash order; the per-member split is computed by Circles, not Swiggy.
