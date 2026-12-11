export default function WhyFits({ items = [] }) {
  return (
    <div className="stack" style={{ gap: 12 }}>
      {items.map((w, i) => (
        <div key={i} className="row" style={{ alignItems: 'flex-start' }}>
          <span className="tick">✓</span>
          <span className="small" style={{ color: 'var(--text)' }}>{w.reason}</span>
        </div>
      ))}
    </div>
  )
}
