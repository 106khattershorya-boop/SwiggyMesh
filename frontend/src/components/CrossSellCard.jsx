import ModePill from './ModePill'

export default function CrossSellCard({ card }) {
  const isIM = card.kind === 'instamart'
  return (
    <div className="card">
      <div className="row between" style={{ marginBottom: 6 }}>
        <span className="eyebrow">{isIM ? '🛒 Instamart' : '🍽️ Dineout'}</span>
        <ModePill mode="simulated" />
      </div>
      <h3 style={{ fontSize: 16 }}>{card.title}</h3>
      <p className="muted small" style={{ margin: '2px 0 12px' }}>{card.subtitle}</p>
      <div className="row between">
        <span className="num">{card.price != null ? `₹${card.price}` : 'Reservation'}</span>
        <button className="btn soft small" onClick={() => alert('Demo only: this card is simulated, no Instamart/Dineout call is made.')}>{card.cta}</button>
      </div>
    </div>
  )
}
