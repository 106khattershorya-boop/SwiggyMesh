# What changed since backend v1.0 (handover completion)

**Verified:** 200 tests pass (the 154 test functions had never been run); demo script and a full HTTP journey pass; frontend builds.

Backend
- Deps pinned (`requirements.txt`, `requirements.lock`, `.python-version`); README layout fixed; `fix_pooling_tests.py` deleted.
- LLM client rewritten: Anthropic or any OpenAI-compatible provider via `LLM_*`; stub kept; `GET /` reports `llm.effective`.
- `POST /dev/reset` added (DEMO_MODE or ENABLE_DEV_ROUTES).
- Mocks: `agent_turn`, `circle_economics` added; proposal/pool/order/track/suggestion/economics mocks are now captured from the real API (11 total).
- Economics extended: student discount, rider batch bonus and ₹/hour, Swiggy margin delta, waterfall, assumptions (still ASSUMED).
- Bugs found and fixed: seed tracking never advanced (now 5 timed stages with gate and rider); `/orders/{pool}/place` never built the cart; suggestions used salted `hash()`; pool `trips_saved` disagreed with economics; Wow! Momo flagged pure-veg; hero proposal gave all 6 members the same dish (solver now diet-first, craving, variety); pool partner had no proposal; only 4 of 10 restaurants had menus (now 10).

Round 3 fixes
- Agent: preferences are parsed by deterministic rules (diet, ₹, minutes, clock times) with the LLM only filling gaps; replies keep the "Got it" line and explain *why* nothing fits.
- Proposals: the Alternative can be switched to; "another option" cycles through every fitting restaurant (`POST /propose` accepts `restaurant_id` / `exclude`).
- Pool screen explains 6 + 3 = 9 students, 8 trips saved.
- Added the missing Swiggy CLI (`swiggy_auth register|login|status|logout`), `live_probe`, a live-order guard, LAN CORS and phone-friendly API URL.

Still open (needs you)
- Live Swiggy MCP untested; live LLM untested without an API key.
- Survey, experiment data, slides, video: templates only, no data invented.
- Economics constants are assumptions until measured.
