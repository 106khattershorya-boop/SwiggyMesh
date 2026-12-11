import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import Layout from '../components/Layout'
import Orbit from '../components/Orbit'
import WhyFits from '../components/WhyFits'
import { Plate } from '../components/Art'
import { ordersApi } from '../api/orders'
import { useCircle } from '../hooks/useCircle'

// % of (budget, diet, time, craving) checks that the proposal meets across members.
function matchPercent(p, signals) {
  let ok = 0, total = 0
  const dishOf = {}
  for (const it of p.items) for (const m of it.assigned_to) dishOf[m] = it
  for (const sg of signals) {
    const share = p.share_per_member.find((s) => s.member_id === sg.member_id)
    total += 3; if (share && share.share <= sg.budget) ok++
    ok++ // diet is a hard filter in the solver
    if (p.eta_min <= sg.time_limit_min) ok++
    if (sg.craving) { total++; const d = (dishOf[sg.member_id]?.name || '').toLowerCase(); if (d.includes(sg.craving.toLowerCase().slice(0, 4))) ok++ }
  }
  return total ? Math.round((100 * ok) / total) : 100
}

export default function Proposal() {
  const nav = useNavigate()
  const { proposal, propose, approve, members, signals, me, notify } = useCircle()
  const [loading, setLoading] = useState(!proposal)
  const [menu, setMenu] = useState(null)
  const [altMenu, setAltMenu] = useState(null)
  const started = useRef(false)
  const seen = useRef([])

  const run = async (opts) => {
    setLoading(true)
    try {
      const p = await propose(opts)
      if (p.restaurant_id && !seen.current.includes(p.restaurant_id)) seen.current.push(p.restaurant_id)
      return p
    } catch { return null } finally { setLoading(false) }
  }
  const first = () => { seen.current = []; return run() }
  const another = async () => {
    const p = await run({ exclude: seen.current })
    if (p && p.status === 'no_fit') { notify("That's every option that fits everyone — back to the best one"); seen.current = []; await run() }
  }
  useEffect(() => { if (!proposal && !started.current) { started.current = true; first() } /* eslint-disable-next-line */ }, [])

  useEffect(() => {
    setMenu(null); setAltMenu(null)
    if (proposal?.restaurant_id) ordersApi.menu(proposal.restaurant_id).then(setMenu).catch(() => {})
    if (proposal?.alternative?.restaurant_id) ordersApi.menu(proposal.alternative.restaurant_id).then(setAltMenu).catch(() => {})
  }, [proposal?.proposal_id])

  const vote = async () => {
    try { if (me) await approve(me.member_id, true); nav('/approve') } catch { /* toast */ }
  }

  const fit = proposal && proposal.status !== 'no_fit'
  const n = proposal?.share_per_member?.length || 1
  const perHead = fit ? Math.round(proposal.total / n) : 0
  const names = signals.map((s) => members.find((m) => m.member_id === s.member_id)?.name || s.member_id)
  const slots = names.slice(0, 8).map((nm, i) => ({ key: `${nm}${i}`, name: nm }))

  return (
    <Layout title="Group Proposal" back="/"
      cta={fit && <>
        <button className="btn" onClick={vote}>Vote Yes</button>
        <button className="btn outline" onClick={() => nav(`/menu/${proposal.restaurant_id}`)}>View Menu</button>
      </>}>
      {loading && <><div className="skeleton" style={{ height: 270 }} /><div className="skeleton" /></>}
      {!loading && !proposal && <div className="card stack"><h3>No proposal yet</h3><button className="btn" onClick={first}>Try again</button></div>}
      {!loading && proposal?.status === 'no_fit' && (
        <div className="card stack">
          <h3>No single restaurant fits everyone 😕</h3>
          <p className="muted small">{proposal.why_fits?.[0]?.reason}</p>
          <button className="btn" onClick={() => nav('/preferences')}>Edit my preferences</button>
          <button className="btn ghost" onClick={first}>Try again</button>
        </div>
      )}
      {!loading && fit && (
        <>
          <Orbit slots={slots} size={290} seat={46} radius={108} lines
            center={<div className="top-match" style={{ width: 104, height: 104 }}><div><div className="tm">TOP MATCH</div><b>{proposal.restaurant}</b></div></div>} />
          <div className="card">
            <div className="row" style={{ alignItems: 'flex-start' }}>
              <div className="thumb"><Plate /></div>
              <div className="grow">
                <span className="match-badge">{matchPercent(proposal, signals)}% MATCH</span>
                <h2 style={{ fontSize: 20, margin: '6px 0 2px' }}>{proposal.restaurant}</h2>
                <div className="small muted">{menu?.cuisine || 'Restaurant'}{menu?.is_veg ? ' · Pure veg' : ''}</div>
                <div className="row small" style={{ marginTop: 8, gap: 8, flexWrap: 'wrap' }}>
                  <b>₹{perHead} per head</b><span className="muted">·</span><b>{proposal.eta_min} min delivery</b>
                </div>
              </div>
            </div>
          </div>
          <div className="card"><h3 style={{ fontSize: 16, marginBottom: 12 }}>Why this fits</h3><WhyFits items={proposal.why_fits} /></div>
          {proposal.alternative && (
            <button className="alt-card" onClick={() => proposal.alternative.restaurant_id ? nav(`/menu/${proposal.alternative.restaurant_id}`) : null}>
              <div className="grow">
                <div className="eyebrow" style={{ color: 'var(--muted)' }}>Alternative option</div>
                <div style={{ fontWeight: 800, fontSize: 16, margin: '2px 0' }}>{proposal.alternative.restaurant}</div>
                <div className="small muted">{proposal.alternative.reason}{altMenu ? ` · ${altMenu.eta_min} min` : ''}</div>
              </div>
              <span className="chev">›</span>
            </button>
          )}
          <button className="btn ghost" onClick={another}>↻ Show me another option</button>
        </>
      )}
    </Layout>
  )
}
