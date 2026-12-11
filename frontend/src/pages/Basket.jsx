import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import Layout from '../components/Layout'
import Avatar from '../components/Avatar'
import ModePill from '../components/ModePill'
import { DietMark } from '../components/DietChips'
import { useCircle } from '../hooks/useCircle'

export default function Basket() {
  const nav = useNavigate()
  const { proposal, pool, econ, members, me, placeOrder, root } = useCircle()
  const [busy, setBusy] = useState(false)
  if (!proposal || !pool) {
    return <Layout title="Group Basket" back="/"><div className="card stack"><p>Vote on a proposal and merge with a nearby circle first.</p><button className="btn" onClick={() => nav('/proposal')}>Go to proposal</button></div></Layout>
  }
  const nameOf = (id) => members.find((m) => m.member_id === id)?.name || id
  const n = pool.member_count
  const mineFood = proposal.total
  const nearbyFood = Math.max(0, pool.total - proposal.total)
  const delivery = econ?.delivery_fee ?? 40
  const discount = econ?.student_discount_total ?? 0
  const grand = pool.total + delivery - discount
  const myShare = proposal.share_per_member.find((s) => s.member_id === me?.member_id)?.share ?? 0
  const youPay = Math.round(myShare + delivery / n - discount / n)
  const mode = root?.mcp_mode === 'live' ? 'live' : 'simulated'

  const place = async () => { setBusy(true); try { await placeOrder(); nav('/tracking') } catch { /* toast */ } finally { setBusy(false) } }
  return (
    <Layout title="Group Basket" back="/pool"
      cta={<button className="btn" disabled={busy} onClick={place}>{busy ? 'Placing…' : `Place order · ₹${grand}`}</button>}>
      <div className="card">
        <div className="row between" style={{ marginBottom: 4 }}><div><div className="eyebrow">From</div><h3 style={{ fontSize: 18 }}>{proposal.restaurant}</h3></div><ModePill mode={mode} label="order" /></div>
        {proposal.items.map((it, i) => (
          <div key={i} className="line">
            <DietMark diet={it.diet} />
            <span className="qty">{it.quantity}×</span>
            <div className="grow"><b>{it.name}</b>
              <div className="row" style={{ gap: 4, marginTop: 3 }}>{it.assigned_to.map((id) => <Avatar key={id} name={nameOf(id)} size={22} />)}</div></div>
            <b className="num">₹{it.price * it.quantity}</b>
          </div>
        ))}
        {nearbyFood > 0 && (
          <div className="line">
            <span className="chev" style={{ width: 28, height: 28 }}>+</span>
            <div className="grow"><b>Nearby circle ({n - signalsCount(proposal)} students)</b><div className="small muted">Same restaurant, merged into this trip</div></div>
            <b className="num">₹{nearbyFood}</b>
          </div>
        )}
      </div>
      <div className="card">
        <div className="line"><span className="grow">Food total ({n} students)</span><b>₹{pool.total}</b></div>
        <div className="line"><span className="grow">One shared delivery fee <span className="muted small">(instead of {n})</span></span><b>₹{delivery}</b></div>
        {discount > 0 && <div className="line"><span className="grow">Pool discount</span><span className="pos">−₹{discount}</span></div>}
        <div className="divider" style={{ margin: '8px 0' }} />
        <div className="total-row"><span>Order total</span><span className="num">₹{grand}</span></div>
      </div>
      <div className="card" style={{ background: 'var(--orange-soft)', boxShadow: 'none' }}>
        <div className="row between"><div><div className="eyebrow">Your share</div><div className="small muted">dish + split delivery − discount</div></div><div className="num" style={{ fontSize: 28, color: 'var(--orange)' }}>₹{youPay}</div></div>
        {econ && <div className="small" style={{ marginTop: 6 }}>Ordering alone would cost ~₹{econ.solo_cost_per_head}. You save ₹{econ.total_saving_per_head ?? econ.saving_per_head}.</div>}
      </div>
      <div className="footer-note">One cash order is placed; each person's share is computed by Circles — payment split is simulated.</div>
    </Layout>
  )
}
const signalsCount = (p) => p.share_per_member.length
