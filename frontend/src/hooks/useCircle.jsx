import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { CIRCLE_ID, DEFAULT_MEMBER, USE_MOCKS } from '../api/client'
import { circlesApi } from '../api/circles'
import { ordersApi } from '../api/orders'

const Ctx = createContext(null)
export const useCircle = () => useContext(Ctx)

const safeGet = (k, d) => { try { return localStorage.getItem(k) || d } catch { return d } }
const safeSet = (k, v) => { try { localStorage.setItem(k, v) } catch { /* ignore */ } }

export function CircleProvider({ children }) {
  const [root, setRoot] = useState(null)
  const [status, setStatus] = useState(null)
  const [memberId, setMemberIdState] = useState(safeGet('sc_member', DEFAULT_MEMBER))
  const [proposal, setProposal] = useState(null)
  const [approvals, setApprovals] = useState({})
  const [pool, setPool] = useState(null)
  const [order, setOrder] = useState(null) // PlaceAck
  const [econ, setEcon] = useState(null)
  const [error, setError] = useState(null)
  const [toast, setToast] = useState(null)
  const [clockOffset, setClockOffset] = useState(0) // server time − browser time (ms)
  const [theme, setThemeState] = useState(safeGet('sc_theme', 'light'))

  useEffect(() => { document.documentElement.dataset.theme = theme }, [theme])
  const setTheme = (t) => { setThemeState(t); safeSet('sc_theme', t) }
  const setMemberId = (id) => { setMemberIdState(id); safeSet('sc_member', id) }
  const notify = useCallback((msg, isErr = false) => {
    setToast({ msg, isErr })
    setTimeout(() => setToast(null), 3200)
  }, [])

  const run = useCallback(async (fn) => {
    setError(null)
    try { return await fn() } catch (e) { setError(e.message); notify(e.message, true); throw e }
  }, [notify])

  const refreshStatus = useCallback(async () => {
    const s = await circlesApi.getStatus(CIRCLE_ID)
    if (s.server_time) setClockOffset(Date.parse(s.server_time) - Date.now())
    setStatus(s)
    return s
  }, [])

  useEffect(() => {
    circlesApi.getRoot().then(setRoot).catch(() => setRoot({ mcp_mode: 'unreachable', llm: { effective: '?' } }))
    refreshStatus().catch((e) => setError(e.message))
  }, [refreshStatus])

  const members = status?.members || []
  const signals = status?.signals || []
  const me = members.find((m) => m.member_id === memberId) || members[0] || null
  const mySignal = signals.find((s) => s.member_id === (me?.member_id)) || null

  const actions = useMemo(() => ({
    signal: (body) => run(async () => { const a = await circlesApi.signal(CIRCLE_ID, body); await refreshStatus(); return a }),
    // opts: {restaurant_id} to switch to a specific restaurant, {exclude:[ids]} for "another option".
    propose: (opts) => run(async () => {
      const p = await circlesApi.propose(CIRCLE_ID, opts)
      setProposal(p); setApprovals({}); setPool(null); setOrder(null); setEcon(null)
      return p
    }),
    approve: (member_id, approved = true) => run(async () => {
      const a = await circlesApi.approve(proposal.proposal_id, { member_id, approved })
      setApprovals(a.approvals)
      return a
    }),
    matchPool: () => run(async () => {
      const p = await circlesApi.matchPool({ circle_id: CIRCLE_ID, proposal_id: proposal.proposal_id })
      setPool(p)
      try { setEcon(await circlesApi.economics(CIRCLE_ID)) } catch { /* optional */ }
      return p
    }),
    placeOrder: () => run(async () => { const o = await ordersApi.placeOrder(pool.pool_id); setOrder(o); return o }),
    loadEconomics: () => run(async () => { const e = await circlesApi.economics(CIRCLE_ID); setEcon(e); return e }),
    resetDemo: () => run(async () => {
      await circlesApi.reset()
      setProposal(null); setApprovals({}); setPool(null); setOrder(null); setEcon(null)
      await refreshStatus()
      notify('Demo reset')
    }),
    refreshStatus,
  }), [run, refreshStatus, proposal, pool, notify])

  const value = {
    root, status, members, signals, me, mySignal, memberId, setMemberId,
    proposal, approvals, pool, order, econ, error, toast, theme, setTheme, notify,
    clockOffset, mocks: USE_MOCKS, circleId: CIRCLE_ID, ...actions,
  }
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}
