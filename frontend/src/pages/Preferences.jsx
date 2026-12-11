import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import Layout from '../components/Layout'
import Orbit from '../components/Orbit'
import DietChips from '../components/DietChips'
import BudgetSlider from '../components/BudgetSlider'
import AgentChat from '../components/AgentChat'
import { useCircle } from '../hooks/useCircle'

export default function Preferences() {
  const nav = useNavigate()
  const { me, mySignal, signal, members, signals } = useCircle()
  const [budget, setBudget] = useState(mySignal?.budget ?? 180)
  const [diet, setDiet] = useState(mySignal?.diet ?? 'veg')
  const [time, setTime] = useState(mySignal?.time_limit_min ?? 30)
  const [craving, setCraving] = useState(mySignal?.craving ?? '')
  const [busy, setBusy] = useState(false)
  const [chat, setChat] = useState(false)

  const inIds = new Set(signals.map((s) => s.member_id))
  const seats = Math.max(6, members.length)
  const slots = Array.from({ length: seats }, (_, i) => {
    const m = members[i]
    return m && inIds.has(m.member_id) ? { key: m.member_id, name: m.name } : { key: `e${i}`, name: null }
  })
  const submit = async () => {
    if (!me) return
    setBusy(true)
    try {
      await signal({ member_id: me.member_id, budget, diet, time_limit_min: time, craving: craving.trim() || null })
      nav('/proposal')
    } catch { /* toast shown */ } finally { setBusy(false) }
  }
  return (
    <Layout title="Preferences" back="/"
      cta={<button className="btn" disabled={busy || !me} onClick={submit}>{busy ? 'Saving…' : 'Set Preferences'} <span>›</span></button>}>
      <Orbit slots={slots} size={240} seat={42} center={<div><div className="num" style={{ fontSize: 34, color: 'var(--orange)' }}>{inIds.size}</div><div className="eyebrow" style={{ color: 'var(--muted)' }}>Joined</div></div>} />
      <div className="card">
        <div className="eyebrow" style={{ marginBottom: 10 }}>01 &nbsp;Your preferences</div>
        <div className="row between" style={{ marginBottom: 6 }}>
          <b style={{ fontSize: 16 }}>What's your budget?</b><span className="max-pill">₹{budget} max</span>
        </div>
        <BudgetSlider value={budget} onChange={setBudget} />
        <div className="divider" />
        <b style={{ fontSize: 16 }}>Dietary preferences</b>
        <div style={{ marginTop: 10 }}><DietChips value={diet} onChange={setDiet} /></div>
        <div className="divider" />
        <div className="row between">
          <div><b style={{ fontSize: 16 }}>Order within</b><div className="small muted">Maximum delivery time</div></div>
          <div className="stepper-ctl">
            <button className="minus" aria-label="Less time" onClick={() => setTime((t) => Math.max(20, t - 5))}>−</button>
            <b style={{ minWidth: 56, textAlign: 'center' }}>{time} min</b>
            <button aria-label="More time" onClick={() => setTime((t) => Math.min(90, t + 5))}>+</button>
          </div>
        </div>
        <div className="divider" />
        <b style={{ fontSize: 16 }}>Craving <span className="muted small" style={{ fontWeight: 500 }}>(optional)</span></b>
        <input className="text-input" style={{ marginTop: 8 }} value={craving} maxLength={60} placeholder="momos, biryani, something cheesy…" onChange={(e) => setCraving(e.target.value)} />
      </div>
      <button className="btn soft" onClick={() => setChat(true)}>💬 Just tell the agent instead</button>
      {chat && <AgentChat onClose={() => setChat(false)} />}
    </Layout>
  )
}
