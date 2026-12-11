import { useEffect, useState } from 'react'
import Layout from '../components/Layout'
import CrossSellCard from '../components/CrossSellCard'
import { CIRCLE_ID } from '../api/client'
import { ordersApi } from '../api/orders'

export default function CrossSell() {
  const [cards, setCards] = useState(null)
  const [err, setErr] = useState(null)
  useEffect(() => { ordersApi.suggestions(CIRCLE_ID).then((s) => setCards(s.cards || [])).catch((e) => setErr(e.message)) }, [])
  return (
    <Layout title="More for your circle" back="/">
      {err && <div className="card warn">{err}</div>}
      {!cards && !err && <div className="skeleton" />}
      {cards?.map((c, i) => <CrossSellCard key={i} card={c} />)}
      <div className="footer-note">Instamart and Dineout cards are simulated in this prototype.</div>
    </Layout>
  )
}
