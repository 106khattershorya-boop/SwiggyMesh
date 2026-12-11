// Mock backend: plays back contract/mocks (copied into src/mocks by
// `npm run sync-mocks`) and keeps just enough local state for the journey to
// feel real. Same method names as the real API modules.
const files = import.meta.glob('../mocks/*.json', { eager: true })
const M = (name) => {
  const mod = files[`../mocks/${name}.json`]
  if (!mod) throw new Error(`Missing mock "${name}". Run npm run sync-mocks.`)
  return JSON.parse(JSON.stringify(mod.default ?? mod))
}

const STAGES = [
  ['placed', 'Order placed', 32],
  ['accepted', 'Restaurant accepted', 26],
  ['preparing', 'Preparing your food', 18],
  ['picked_up', 'Rider picked up', 8],
  ['delivered_at_gate', 'Delivered at H1 Gate A', 0],
]
const STEP_MS = 6000
const state = { signals: {}, approvals: {}, placedAt: null }
const wait = (ms = 250) => new Promise((r) => setTimeout(r, ms))

export const mockApi = {
  async getRoot() { return { app: 'Swiggy Circles (mock data)', mcp_mode: 'mock', llm: { effective: 'stub' } } },
  async getStatus() {
    await wait()
    const s = M('circles_status')
    for (const [mid, sig] of Object.entries(state.signals)) {
      s.signals = s.signals.filter((x) => x.member_id !== mid).concat(sig)
    }
    return s
  },
  async signal(_cid, body) {
    await wait()
    const ack = { ...M('circles_signal'), ...body, signal_at: new Date().toISOString() }
    state.signals[body.member_id] = ack
    return ack
  },
  async propose(_cid, opts) {
    await wait(700); state.approvals = {}
    // Switching restaurant or asking for another option plays the captured alternative.
    const alt = opts?.restaurant_id ? opts.restaurant_id === M('proposals_propose_alt').restaurant_id : (opts?.exclude?.length > 0)
    const p = M(alt ? 'proposals_propose_alt' : 'proposals_propose')
    if (opts?.exclude?.includes(p.restaurant_id)) {
      return { ...p, status: 'no_fit', restaurant: null, restaurant_id: null, items: [], share_per_member: [], total: 0, alternative: null,
        why_fits: [{ kind: 'other', reason: 'Those were all the restaurants that fit everyone tonight.' }] }
    }
    return p
  },
  async approve(_pid, body) {
    await wait(200)
    state.approvals[body.member_id] = body.approved
    const ids = M('circles_status').members.map((m) => m.member_id)
    return {
      proposal_id: M('proposals_propose').proposal_id,
      approvals: { ...state.approvals },
      ready_to_place: ids.every((id) => state.approvals[id] === true),
    }
  },
  async matchPool() { await wait(900); return M('pools_match') },
  async placeOrder() { await wait(600); state.placedAt = Date.now(); return M('orders_place') },
  async track() {
    await wait(120)
    const t = M('orders_track')
    const idx = Math.min(STAGES.length - 1, Math.floor((Date.now() - (state.placedAt || Date.now())) / STEP_MS))
    t.current_stage = STAGES[idx][0]
    t.eta_min = STAGES[idx][2]
    t.events = STAGES.slice(0, idx + 1).map(([stage, label, eta]) => ({ stage, label, eta_min: eta, occurred_at: new Date().toISOString() }))
    return t
  },
  async menu(rid) {
    await wait(200)
    const key = `../mocks/menu_${rid}.json`
    return files[key] ? M(`menu_${rid}`) : M('menu_r6')
  },
  async suggestions() { await wait(); return M('suggestions') },
  async economics() { await wait(); return M('circle_economics') },
  async agentTurn(_cid, body) {
    await wait(700)
    const a = M('agent_turn')
    a.history = [...(body.history || []), { role: 'user', content: body.message }, { role: 'assistant', content: a.reply }]
    return a
  },
  async reset() { state.signals = {}; state.approvals = {}; state.placedAt = null; return { reset: true } },
}
