import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import Layout from '../components/Layout'
import Avatar from '../components/Avatar'
import { DietMark } from '../components/DietChips'
import { Plate } from '../components/Art'
import { ordersApi } from '../api/orders'
import { useCircle } from '../hooks/useCircle'

export default function Menu() {
  const { restaurantId } = useParams()
  const nav = useNavigate()
  const { proposal, propose, members } = useCircle()
  const [menu, setMenu] = useState(null)
  const [err, setErr] = useState(null)
  const [filter, setFilter] = useState('all')
  const [busy, setBusy] = useState(false)
  useEffect(() => { setMenu(null); ordersApi.menu(restaurantId).then(setMenu).catch((e) => setErr(e.message)) }, [restaurantId])

  const isCurrent = proposal?.restaurant_id === restaurantId
  const nameOf = (id) => members.find((m) => m.member_id === id)?.name || id
  const items = (menu?.items || []).filter((i) => filter === 'all' || (filter === 'veg' ? ['veg', 'jain'].includes(i.diet) : i.diet === 'non_veg'))

  const switchTo = async () => {
    setBusy(true)
    try { await propose({ restaurant_id: restaurantId }); nav('/proposal') } catch { /* toast */ } finally { setBusy(false) }
  }
  return (
    <Layout title="Menu" back
      cta={isCurrent
        ? <button className="btn" onClick={() => nav('/proposal')}>Back to proposal</button>
        : <button className="btn" disabled={busy || !menu} onClick={switchTo}>{busy ? 'Switching…' : `Switch to ${menu?.name || 'this restaurant'}`}</button>}>
      {err && <div className="card warn">{err}</div>}
      {!menu && !err && <><div className="skeleton" /><div className="skeleton" style={{ height: 220 }} /></>}
      {menu && (
        <>
          <div className="card row">
            <div className="thumb"><Plate hue={isCurrent ? 0 : 1} /></div>
            <div className="grow">
              {!isCurrent && <span className="pill neutral">Alternative option</span>}
              {isCurrent && <span className="match-badge">TOP MATCH</span>}
              <h2 style={{ fontSize: 21, margin: '6px 0 2px' }}>{menu.name}</h2>
              <div className="small muted">{menu.cuisine}{menu.is_veg ? ' · Pure veg' : ''}</div>
              <div className="small" style={{ marginTop: 6 }}><b>{menu.eta_min} min</b> delivery · ₹{menu.price_for_two} for two</div>
            </div>
          </div>

          {isCurrent && (
            <div className="card">
              <div className="eyebrow" style={{ marginBottom: 8 }}>Picked for your circle</div>
              {proposal.items.map((it, i) => (
                <div key={i} className="picked">
                  <div className="row between"><div className="row"><DietMark diet={it.diet} /><b>{it.quantity > 1 ? `${it.quantity}× ` : ''}{it.name}</b></div><b>₹{it.price * it.quantity}</b></div>
                  <div className="row" style={{ marginTop: 6, gap: 6, flexWrap: 'wrap' }}>
                    {it.assigned_to.map((id) => <span key={id} className="row small muted" style={{ gap: 4 }}><Avatar name={nameOf(id)} size={20} />{nameOf(id)}</span>)}
                  </div>
                </div>
              ))}
            </div>
          )}
          {!isCurrent && <div className="card small muted">This is the alternative the agent found. Switching rebuilds the group proposal around it, with a dish for each person.</div>}

          <div className="card">
            <div className="row between" style={{ marginBottom: 4 }}>
              <b style={{ fontSize: 16 }}>Full menu</b>
              <div className="chips">
                {[['all', 'All'], ['veg', 'Veg'], ['non_veg', 'Non-veg']].map(([id, l]) => <button key={id} className={`chip ${filter === id ? 'on' : ''}`} style={{ padding: '5px 11px', fontSize: 12 }} onClick={() => setFilter(id)}>{l}</button>)}
              </div>
            </div>
            {items.length === 0 && <div className="small muted" style={{ padding: 8 }}>Nothing in this filter.</div>}
            {items.map((i) => (
              <div key={i.item_id} className="menu-item">
                <div style={{ paddingTop: 3 }}><DietMark diet={i.diet} /></div>
                <div className="grow" style={{ fontWeight: 700 }}>{i.name}</div>
                <div className="price">₹{i.price}</div>
              </div>
            ))}
          </div>
        </>
      )}
    </Layout>
  )
}
