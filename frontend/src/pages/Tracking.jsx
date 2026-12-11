import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import Layout from '../components/Layout'
import Orbit from '../components/Orbit'
import ModePill from '../components/ModePill'
import TimelineStepper from '../components/TimelineStepper'
import CrossSellCard from '../components/CrossSellCard'
import { CIRCLE_ID } from '../api/client'
import { ordersApi } from '../api/orders'
import { usePolling } from '../hooks/usePolling'
import { useCircle } from '../hooks/useCircle'

export default function Tracking() {
  const nav = useNavigate()
  const { order, members, signals, econ, notify } = useCircle()
  const [track, setTrack] = useState(null)
  const [cards, setCards] = useState([])
  const [err, setErr] = useState(null)
  const delivered = track?.current_stage === 'delivered_at_gate'

  usePolling(async () => {
    try { setTrack(await ordersApi.track(order.order_id)); setErr(null) } catch (e) { setErr(e.message) }
  }, 2500, !!order && !delivered)
  useEffect(() => { ordersApi.suggestions(CIRCLE_ID).then((s) => setCards(s.cards || [])).catch(() => {}) }, [])

  if (!order) {
    return (
      <Layout title="Order Tracking" back="/">
        <div className="card stack"><h3>No active order</h3><p className="muted small">Vote on a proposal, merge with a nearby circle and place the order to track it here.</p>
          <button className="btn" onClick={() => nav('/')}>Go to circle</button></div>
      </Layout>
    )
  }
  const slots = signals.slice(0, 8).map((s) => ({ key: s.member_id, name: members.find((m) => m.member_id === s.member_id)?.name || s.member_id, badge: '✓', ring: 'green' }))
  const gate = track?.gate_point
  return (
    <Layout title="Order Tracking" back="/" right={<ModePill mode={track?.mode || order.mode} />}>
      <Orbit slots={slots} size={240} seat={42} radius={88}
        center={<div className="top-match" style={{ width: 70, height: 70, color: 'var(--green)', fontSize: 26 }}>✓</div>} />
      <div className="center" style={{ marginTop: -4 }}>
        <div style={{ fontSize: 22, fontWeight: 800 }}>Everyone paid</div>
        <div className="muted small">Your circle is all set · <span className="pill sim">payment simulated</span></div>
      </div>
      <div className="card">
        <div className="row between">
          <div><div className="eyebrow">Tracking circle order</div>
            <div className="num" style={{ fontSize: 30 }}>{delivered ? 'Delivered 🎉' : `ETA ${track?.eta_min ?? '–'} min`}</div>
            <div className="small muted">📍 Arriving at {gate || 'your gate point'}</div></div>
          <div style={{ textAlign: 'right' }}><div className="small">🛵</div><b className="small">{track?.rider_label || 'Finding a rider…'}</b></div>
        </div>
        {econ && <div style={{ marginTop: 10 }}><span className="pill orange">You save ₹{econ.total_saving_per_head ?? econ.saving_per_head} per head</span></div>}
      </div>
      <div className="card">
        {track ? <TimelineStepper current={track.current_stage} events={track.events} gate={gate} /> : <div className="skeleton" />}
        {err && <div className="small warn" style={{ marginTop: 8 }}>{err}</div>}
      </div>
      <div className="card">
        <div className="eyebrow">Meet your circle</div>
        <div style={{ fontWeight: 800, fontSize: 17, margin: '4px 0' }}>Meet at {gate || 'the gate point'}</div>
        <div className="small muted">Keep your phone handy — one rider, one hand-off for everyone.</div>
      </div>
      {cards.length > 0 && <><h3 style={{ margin: '4px 0 0' }}>{delivered ? 'Next time' : 'While you wait'}</h3>{cards.map((c, i) => <CrossSellCard key={i} card={c} />)}</>}
      <div className="small muted center">Order {order.order_id} · pool {order.pool_id}</div>
      <button className="fab" onClick={() => notify('Simulated: calling the courier / opening the group chat')}>📞 Call courier / chat group</button>
    </Layout>
  )
}
