import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import Layout from '../components/Layout'
import Orbit from '../components/Orbit'
import Avatar from '../components/Avatar'
import AgentChat from '../components/AgentChat'
import { useCircle } from '../hooks/useCircle'
import { usePolling } from '../hooks/usePolling'
import { useCountdown, fmtClock } from '../hooks/useCountdown'

const WINDOW_SEC = 15 * 60

export default function CircleHome() {
  const nav = useNavigate()
  const { status, members, signals, me, mySignal, error, refreshStatus, clockOffset } = useCircle()
  const [chat, setChat] = useState(false)
  usePolling(refreshStatus, 4000, true)
  const left = useCountdown(status?.window_closes_at, clockOffset)

  if (!status) {
    return (
      <Layout home pill="Swiggy Circles" note={false}>
        {error ? (
          <div className="card stack">
            <h3>Couldn't load your circle</h3>
            <p className="muted small">{error}</p>
            <button className="btn" onClick={() => refreshStatus().catch(() => {})}>Try again</button>
          </div>
        ) : <><div className="skeleton" style={{ height: 300 }} /><div className="skeleton" /></>}
      </Layout>
    )
  }
  const inIds = new Set(signals.map((s) => s.member_id))
  const seats = Math.max(6, members.length)
  const slots = Array.from({ length: seats }, (_, i) => {
    const m = members[i]
    return m && inIds.has(m.member_id) ? { key: m.member_id, name: m.name } : { key: `e${i}`, name: null }
  })
  const countingDown = left != null && left > 0
  const clock = countingDown ? fmtClock(left) : null
  const frac = countingDown ? left / WINDOW_SEC : status.is_open ? 1 : 0
  const others = signals.filter((s) => s.member_id !== me?.member_id)
  const shown = others.slice(0, 3).map((s) => members.find((m) => m.member_id === s.member_id)?.name || s.member_id)
  const poolName = (status.name.split('·')[1] || status.name).trim()
  const open = status.is_open

  return (
    <Layout home pill={status.name} note={false}>
      <div className="hero-title" style={{ marginTop: 4 }}>Swiggy <span className="orange">Circles</span></div>
      <Orbit slots={slots} size={300} seat={50} progress={frac}
        center={<div className="moon">🌙</div>} />
      <div className="center">
        <div style={{ fontSize: 22, fontWeight: 800 }}>
          {clock ? <>Window closes in <span className="orange num">{clock}</span></> : open ? 'Window is open' : 'Window closed'}
        </div>
        <div className="muted small" style={{ marginTop: 4 }}>
          {Math.max(0, seats - inIds.size) > 0 ? `${seats - inIds.size} friends can join this circle` : 'Your circle is full'}
        </div>
      </div>
      <button className="btn soft sm" style={{ alignSelf: 'center' }} onClick={() => setChat(true)}>💬 Tell the agent what you want</button>
      <div style={{ height: 150 }} />

      <div className="sheet">
        <div className="row" style={{ gap: 7 }}><span className="dot" style={{ background: 'var(--orange)' }} /><span className="eyebrow">Circle is live</span></div>
        <div style={{ fontSize: 20, fontWeight: 800, margin: '4px 0 10px' }}>Starting {poolName} Pool</div>
        <div className="row between" style={{ marginBottom: 10 }}>
          <div className="row">
            <div className="avatar-stack">
              {shown.map((n) => <Avatar key={n} name={n} size={30} />)}
              {others.length > 3 && <span className="more-bub">+{others.length - 3}</span>}
            </div>
          </div>
          <span className="small muted">{others.length} friends waiting</span>
        </div>
        <div className="row between small" style={{ marginBottom: 6 }}>
          <span className="muted">Pool window</span>
          <b>{clock ? `${clock} left` : open ? 'open' : 'closed'}</b>
        </div>
        <div className="progress" style={{ marginBottom: 14 }}><i style={{ width: `${Math.round(frac * 100)}%` }} /></div>
        {!mySignal ? (
          <button className="btn" disabled={!open} onClick={() => nav('/preferences')}>I'm in <span>›</span></button>
        ) : (
          <div className="row">
            <button className="btn outline" style={{ flex: 1 }} onClick={() => nav('/preferences')}>Edit</button>
            <button className="btn" style={{ flex: 2 }} onClick={() => nav('/proposal')}>You're in · See proposal ›</button>
          </div>
        )}
      </div>
      {chat && <AgentChat onClose={() => setChat(false)} />}
    </Layout>
  )
}
