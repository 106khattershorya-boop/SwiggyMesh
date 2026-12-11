import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import Layout from '../components/Layout'
import Orbit from '../components/Orbit'
import Avatar from '../components/Avatar'
import { useCircle } from '../hooks/useCircle'

export default function ApproveShare() {
  const nav = useNavigate()
  const { proposal, approvals, approve, members, signals, me } = useCircle()
  const [busy, setBusy] = useState(false)
  if (!proposal) {
    return <Layout title="Votes" back="/"><div className="card stack"><p>No proposal to vote on yet.</p><button className="btn" onClick={() => nav('/proposal')}>Get a proposal</button></div></Layout>
  }
  const signalled = signals.map((s) => s.member_id)
  const votedIds = signalled.filter((id) => approvals[id] === true)
  const ready = signalled.length > 0 && votedIds.length === signalled.length
  const myShare = me ? proposal.share_per_member.find((s) => s.member_id === me.member_id) : null
  const iVoted = me && approvals[me.member_id] === true
  const nameOf = (id) => members.find((m) => m.member_id === id)?.name || id

  const voteMine = async () => { setBusy(true); try { await approve(me.member_id, true) } catch { /* toast */ } finally { setBusy(false) } }
  const simulate = async () => {
    setBusy(true)
    try { for (const id of signalled) if (approvals[id] !== true) { await approve(id, true); await new Promise((r) => setTimeout(r, 280)) } }
    catch { /* toast */ } finally { setBusy(false) }
  }
  const slots = signalled.slice(0, 8).map((id) => ({ key: id, name: nameOf(id), badge: approvals[id] === true ? '✓' : null, ring: approvals[id] === true ? 'green' : null }))

  return (
    <Layout title="Everyone's votes" back="/proposal"
      cta={ready
        ? <button className="btn" onClick={() => nav('/pool')}>Merge with nearby circle ›</button>
        : <>
            <button className="btn" disabled={busy || iVoted} onClick={voteMine}>{iVoted ? 'You voted ✓' : `Vote Yes${myShare ? ` · ₹${myShare.share}` : ''}`}</button>
            <button className="btn outline" disabled={busy} onClick={simulate}>Demo: all vote</button>
          </>}>
      <Orbit slots={slots} size={270} seat={46} radius={100}
        center={<div><div className="num" style={{ fontSize: 30, color: 'var(--orange)' }}>{votedIds.length}/{signalled.length}</div><div className="eyebrow" style={{ color: 'var(--muted)' }}>Voted yes</div></div>} />
      <div className="card">
        <div className="row between" style={{ marginBottom: 6 }}><h3 style={{ fontSize: 16 }}>{proposal.restaurant}</h3><b className="num">₹{proposal.total}</b></div>
        {proposal.share_per_member.map((sh) => (
          <div key={sh.member_id} className="line">
            <Avatar name={nameOf(sh.member_id)} size={34} />
            <div className="grow"><b>{nameOf(sh.member_id)}</b>{sh.member_id === me?.member_id && <span className="muted"> (you)</span>}<div className="small muted">{sh.items.join(', ')}</div></div>
            <b className="num">₹{sh.share}</b>
            <span className={approvals[sh.member_id] ? 'ok' : 'muted'}>{approvals[sh.member_id] ? '✓' : '…'}</span>
          </div>
        ))}
      </div>
    </Layout>
  )
}
