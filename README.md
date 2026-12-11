# Swiggy Circles

**The campus ordering network** — an AI agent that gets a hostel to agree on
dinner, and a pooled delivery that makes it cheaper for everyone.

Food for Thought 2.0 · Swiggy Student Case Competition · Prototype.

> **One-line pitch.** Students already want to order together, but they lose
> time and money finding people, agreeing on food and splitting bills. Swiggy
> Circles turns each hostel, floor and friend group into a standing circle,
> uses an AI agent to resolve everyone's budget, diet and time limits into one
> order, and pools nearby orders into a single delivery. The delivery savings
> fund the student discount, so the model grows without a subsidy.

## What this repo is

A prototype that demonstrates **one end-to-end journey** on video:

> Friday, 10:05 pm → Aanya taps "I'm in" in Hostel H1 · Late Night → 5 friends
> join → the agent collects budgets (₹100–200), diets and "food by 10:45" →
> proposes one restaurant where every member gets a dish that fits their diet
> and budget → members approve their shares → the order is pooled with the
> Floor-2 circle from the same hostel (9 students, one rider, one gate
> hand-off) → tracking → Instamart suggestion for midnight snacks.

The agent runs as a LangGraph state machine across seven steps: **intake →
retrieve → optimise → cart → pool & split → place & track → cross-sell**. The
backend exposes one endpoint per step, plus the circle management endpoints.

## Architecture

```
React (Vite)  →  FastAPI  →  LangGraph agent  →  Swiggy MCP (Food / Instamart / Dineout)
                                  │
                                  └── pooling module (our own logic)
```

- **Frontend**: React + Vite, mobile-first, plain CSS design tokens (`frontend/`).
- **Backend** (Dev A): Python + FastAPI + LangGraph. In-memory state with a JSON seed.
- **MCP wrapper**: one client class that switches between `live` (real Swiggy
  MCP) and `seed` (local dataset) modes. Any step the sandbox does not allow
  is simulated and labelled `mode: "simulated"` in the response — and called
  out in the demo video.

## Quick start

### Backend

Python 3.10 or newer (verified on 3.12). Versions are pinned in
`requirements.txt`; `requirements.lock` is the full freeze.

```bash
cd backend
python -m venv venv && source venv/bin/activate   # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
pytest -q                                          # 200 tests, ~3 s, offline
DEMO_MODE=true uvicorn app.main:app                # no --reload while demoing
```

The API is live at http://localhost:8000 — interactive docs at
http://localhost:8000/docs. `GET /` reports the active MCP mode and whether the
LLM is `live` or `stub`.

Reproducible end-to-end run (prints all 7 steps):

```bash
DEMO_MODE=true MCP_MODE=seed LLM_MODE=stub python scripts/run_demo.py
```

Reset between demo takes without restarting (needs `DEMO_MODE=true` or
`ENABLE_DEV_ROUTES=true`): `curl -X POST localhost:8000/dev/reset`.

Run the test suite:

```bash
pytest -q
```

Regenerate the OpenAPI contract after any schema change:

```bash
python -m app.tools.dump_openapi --out ../contract/openapi.yaml
```

### Frontend

```bash
cd frontend
npm install
cp .env.example .env     # VITE_API_URL, VITE_USE_MOCKS
npm run dev              # http://localhost:5173
```

With `VITE_USE_MOCKS=true` the app plays the committed JSON in
`contract/mocks/` (bundled at build time, no backend needed). Set it to
`false` and the same screens call the real API at `VITE_API_URL`.

## Configuration

| Variable        | Default                                  | Description                                                          |
|-----------------|------------------------------------------|----------------------------------------------------------------------|
| `MCP_MODE`      | `seed`                                   | `live` = call real Swiggy MCP · `seed` = use the local seeded dataset|
| `DEMO_MODE`     | `false`                                  | `true` = seeds the hero circle + pool partner at boot                |
| `LLM_MODE`      | `auto`                                   | `auto` = live if a provider is configured, else stub · `live` · `stub`|
| `LLM_PROVIDER`  | `auto`                                   | `anthropic` · `openai` (any OpenAI-compatible URL) · `zai` · `auto`  |
| `LLM_API_KEY`   | *(empty)*                                | Provider key. Never commit it.                                       |
| `LLM_MODEL` / `LLM_BASE_URL` | *(provider default)*        | Override model / endpoint (Groq, OpenRouter, Ollama...)             |
| `SEED_TRACK_STEP_SECONDS` | `8`                            | Seconds per simulated tracking stage (5 stages)                      |
| `ENABLE_DEV_ROUTES` | `false`                              | Enables `POST /dev/reset` outside `DEMO_MODE`                        |
| `CORS_ORIGINS`  | `http://localhost:5173,...`              | Comma-separated allowed origins for the frontend                     |

See `backend/.env.example`.

## API contract

The contract is defined once as Pydantic models in
`backend/app/models/schemas.py` and exposed two ways:

1. Live, at `GET /openapi.json` (and `/docs` for the Swagger UI).
2. As a committed YAML file at `contract/openapi.yaml`, regenerated by
   `python -m app.tools.dump_openapi`.

| Endpoint                          | Purpose                                              |
|-----------------------------------|------------------------------------------------------|
| `POST /circles`                   | Create a circle (hostel, floor, group)               |
| `POST /circles/{id}/signal`       | Member taps "I'm in" with preferences                |
| `GET  /circles/{id}/status`       | Who is in tonight, window open or closed             |
| `POST /circles/{id}/propose`      | Run the agent on all preferences → one proposal      |
| `POST /proposals/{id}/approve`    | A member approves their share                        |
| `POST /pools/match`               | Match with other circles in the same window          |
| `POST /orders/{pool_id}/place`    | Place the pooled order (MCP or simulated)            |
| `GET  /orders/{id}/track`         | Status timeline for the tracking screen              |
| `GET  /suggestions/{circle_id}`   | Cross-sell (Instamart snack, Dineout outing)         |
| `GET  /circles/{id}/economics`    | Slide-4 numbers: student, rider, Swiggy, CO₂         |
| `POST /circles/{id}/agent`        | Conversational path (call repeatedly with `history`) |
| `GET  /mocks`, `/mocks/{name}`    | The 11 contract-shaped mocks                         |
| `POST /dev/reset`                 | Wipe and reseed state between demo takes             |

Every response that touches MCP carries a `mode` field (`"live"` or
`"simulated"`) so the demo video can honestly state which steps used real
Swiggy MCP calls and which were simulated.

## Repository layout

```
swiggy-circles/
├── README.md                  this file
├── .gitignore
├── contract/                  shared contract (backend writes, frontend reads)
│   ├── openapi.yaml           regenerate after any schema change
│   └── mocks/                 11 JSON mocks captured from the real backend
├── backend/                   FastAPI + LangGraph agent
│   ├── requirements.txt       pinned (requirements.lock = full freeze)
│   ├── pytest.ini  .env.example
│   ├── app/
│   │   ├── main.py            FastAPI entry
│   │   ├── config.py          env: MCP_MODE, LLM_*, DEMO_MODE, CORS
│   │   ├── api/               routes: circles, proposals, pools, orders,
│   │   │                      suggestions, agent, auth, mocks, dev, health
│   │   ├── models/schemas.py  Pydantic models = the contract
│   │   ├── agent/             LangGraph graph + state
│   │   ├── services/          proposal_generator, pooling, economics,
│   │   │                      suggestions, demo_seed
│   │   ├── store/memory.py    in-memory state
│   │   └── tools/             mcp_client, swiggy_auth, llm_client,
│   │                          seed_mocks, dump_openapi
│   ├── data/seed/             restaurants, menus (10), hostels JSON
│   ├── scripts/run_demo.py    reproducible end-to-end demo
│   └── tests/                 200 tests
├── frontend/                  React (Vite) mobile-first app
└── docs/                      SWIGGY_MCP.md, survey/, experiment/, slides/, video/
```

## How the two halves stay in sync

- **Contract first.** Schemas live in `backend/app/models/schemas.py` and are
  mirrored to `contract/openapi.yaml`. Any field change is announced in the
  team chat the same hour and committed in the same commit.
- **Mocks unblock the frontend.** `contract/mocks/*.json` are hand-written to
  match the Friday-10-pm hero journey, so the frontend can be built against
  them before the real backend logic exists.
- **Two integration checkpoints.** The frontend runs against mocks until the
  first checkpoint, then swaps `USE_MOCKS=false` to call the real API.

## What never gets committed

`.env` files, API keys, any Swiggy credentials, `venv/`, `node_modules/`,
`__pycache__/`, large video files. The repo stays **private** until Swiggy's
rules are checked and any required approval is in hand — submitted materials
must not be shared on public platforms without Swiggy's prior approval.

## Primary campus research

The competition rules require primary campus research. The `docs/` folder
holds the survey form and responses, the one-floor pooling experiment log,
and the unit-economics model built from those real numbers. No bracketed
placeholders survive into the final submission.

## Live Swiggy and phone testing
- Real Swiggy MCP: see `docs/LIVE_TESTING.md` (`python -m app.tools.swiggy_auth login`, `python -m app.tools.live_probe`). Orders are blocked unless `SWIGGY_ALLOW_LIVE_ORDERS=true`.
- Phone on the same Wi-Fi: run the backend with `uvicorn app.main:app --host 0.0.0.0`, the frontend with `npm run dev` (already exposed), allow ports 8000/5173 in Windows Firewall, and open `http://<laptop-ip>:5173`. The app talks to the API on the same host automatically.
