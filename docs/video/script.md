# Demo video script

Setup: `DEMO_MODE=true uvicorn app.main:app` (no --reload), frontend `npm run dev`,
`POST /dev/reset` (or ⚙️ → Reset) before each take. Record in MCP seed mode.

| # | Screen | Say | Live or simulated |
|---|---|---|---|
| 1 | Circle Home | "Hostel H1, Friday 10 pm. Everyone taps I'm in." | App + API live; data seeded |
| 2 | Preferences | Budget, diet, food-by time | Real API |
| 3 | Proposal | One restaurant, a dish per diet, "why this fits" | Real constraint solver |
| 4 | Approve | Shares per person | Real API; **payment split simulated** |
| 5 | Pool | Two circles, one rider, one gate | Real matcher |
| 6 | Tracking | Five stages | **Simulated** (seed mode); pill shows it |
| 7 | Cross-sell | Instamart / Dineout cards | **Simulated** cards |
| 8 | Impact | Student / rider / Swiggy / planet | Model with **assumed** constants |

Call the agent "AI" only if `GET /` shows `llm.effective: live` (set `LLM_API_KEY`);
with the stub it returns canned text — say so.
Never record with MCP_MODE=live unless you ran one controlled test order and cancelled it.
