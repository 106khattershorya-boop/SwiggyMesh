# Swiggy Circles — frontend

React + Vite, mobile-first (390 px), plain CSS tokens, dark "Late Night" theme by default (light toggle in ⚙️).

```bash
npm install
cp .env.example .env
npm run dev        # http://localhost:5173
npm run build
```

`VITE_USE_MOCKS=true` plays `contract/mocks/*.json` (copied by `npm run sync-mocks`); `false` calls the API at `VITE_API_URL`.
Backend for live mode: `DEMO_MODE=true uvicorn app.main:app` in `../backend`.

Screens: Circle Home → Preferences → I'm in → Proposal → Approve → Pool → Tracking (+ Cross-sell) and Impact.
The ⚙️ drawer switches the acting member, theme, and resets demo state.
