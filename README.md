# Swiggy Circles

The campus ordering network — an AI agent that gets a hostel to agree on dinner,
and a pooled delivery that makes it cheaper for everyone.

Food for Thought 2.0 · Swiggy Student Case Competition · Prototype.

## Stack
- **Backend:** Python, FastAPI, LangGraph (Dev A)
- **Frontend:** React (Vite) (Dev B)
- **MCP:** Swiggy MCP (Food / Instamart / Dineout) with a seeded fallback when live access is unavailable

## Quick start (backend, under 10 minutes)

```bash
cd backend
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload
```

The API is live at http://localhost:8000 — interactive docs at http://localhost:8000/docs.

Run the smoke tests:

```bash
pytest -q
```

## Configuration

| Variable       | Default                              | Description                                                                |
|----------------|--------------------------------------|----------------------------------------------------------------------------|
| `MCP_MODE`     | `seed`                               | `live` = call real Swiggy MCP · `seed` = use the local seeded dataset      |
| `DEMO_MODE`    | `false`                              | `true` = fixed seeds + cached proposal → a repeatable demo video           |
| `CORS_ORIGINS` | `http://localhost:5173,...`          | Comma-separated allowed origins for the frontend                           |

See `backend/.env.example`.

## Repo layout

```
swiggy-circles/
├── backend/      # Dev A — FastAPI + LangGraph agent
├── frontend/     # Dev B — React (Vite)
├── contract/     # shared OpenAPI + mocks (Dev A writes, both read)
└── docs/         # survey, experiment, economics, slides
```

## Build status

M1 — skeleton + FastAPI boots. The full backend milestone plan lives in
`docs/backend-milestones.md` (one commit-sized milestone at a time).

## Rules reminder

Submitted materials must not be shared on public platforms without Swiggy's prior
approval. Keep this repo private until the rules are checked and any approval is in hand.
