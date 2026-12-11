import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import Layout from '../components/Layout'
import Avatar from '../components/Avatar'
import ModePill from '../components/ModePill'
import { Scooter } from '../components/Art'
import { useCircle } from '../hooks/useCircle'

const nameFor = (members, id) => members.find((m) => m.member_id === id)?.name || id

export default function PoolStatus() {
  const nav = useNavigate()
  const { proposal, pool, matchPool, members, signals, root } = useCircle()
  const [loading, setLoading] = useState(!pool)
  const started = useRef(false)
  useEffect(() => {
    if (!proposal || pool || started.current) return
    started.current = true
    matchPool().catch(() => {}).finally(() => setLoading(false))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  if (!proposal) return <Layout title="Pooled & Merged" back="/"><div className="card stack"><p>Get a proposal and vote first.</p><button className="btn" onClick={() => nav('/proposal')}>Get a proposal</button></div></Layout>

  const mine = signals.length
  const others = pool ? Math.max(0, pool.member_count - mine) : 0
  const dishes = proposal.items.reduce((a, i) => a + i.quantity, 0) + others
  const retry = () => { started.current = true; setLoading(true); matchPool().catch(() => {}).finally(() => setLoading(false)) }
  const mine6 = signals.slice(0, 6).map((s) => nameFor(members, s.member_id))

  return (
    <Layout title="Pooled & Merged" back="/approve"
      cta={pool && <button className="btn" onClick={() => nav('/basket')}>View Group Basket ({dishes}) ›</button>}>
      {loading && <div className="skeleton" style={{ height: 260 }} />}
      {!loading && !pool && <div className="card stack"><p>Couldn't match a pool.</p><button className="btn" onClick={retry}>Try again</button></div>}
      {pool && (
        <>
          <div className="merge-art">
            <div className="row" style={{ justifyContent: 'center', gap: 26 }}>
              <div className="avatar-stack">{mine6.map((n) => <Avatar key={n} name={n} size={30} />)}</div>
              <div className="row" style={{ gap: 4 }}>{Array.from({ length: Math.min(others, 4) }, (_, i) => <Avatar key={i} name={`Nearby ${i}`} size={30} />)}</div>
            </div>
            <div className="center orange" style={{ fontSize: 22, margin: '4px 0' }}>↓ &nbsp; ↓</div>
            <div className="center"><span className="merge-pill"><span className="orange">👥</span> {pool.member_count} students · 1 trip</span></div>
          </div>
          <div className="row between" style={{ alignItems: 'flex-end' }}>
            <div>
              <div className="eyebrow">Smarter delivery</div>
              <div className="big-saved">{pool.trips_saved} trips<br />saved!</div>
            </div>
            <Scooter width={170} />
          </div>
          <div className="center"><span className="pill orange">📍 Pooled · {pool.gate_point}</span></div>
          <div className="center small muted" style={{ margin: '-4px 6px 0' }}>
            Your circle ({mine}) + a nearby circle ({others}) from the same hostel merged into <b style={{ color: 'var(--text)' }}>1 delivery trip</b>
            — instead of {pool.member_count} separate orders.
          </div>
          <div className="card">
            <div className="row between">
              <b style={{ fontSize: 16 }}>One route. More happy students.</b>
              <ModePill mode={root?.mcp_mode === 'live' ? 'live' : 'simulated'} />
            </div>
            <div className="route-line"><i style={{ left: 0 }} /><i style={{ left: '25%' }} /><i style={{ left: '50%' }} /><i style={{ left: '75%' }} /><i className="end" style={{ right: 0 }} /></div>
            <div className="row between small"><span><b>1</b> Delivery partner</span><span><b>{pool.rooms.length}</b> Rooms</span></div>
            <div className="row between small muted" style={{ marginTop: 2 }}><span>Restaurant</span><span>{pool.gate_point}</span></div>
          </div>
        </>
      )}
    </Layout>
  )
}
