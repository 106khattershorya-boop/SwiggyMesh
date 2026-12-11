import Avatar, { AvatarWithBadge } from './Avatar'

// Members placed around a circle. `slots` = [{ key, name?, ring?, badge? }];
// a slot without a name is an empty dashed seat. `center` is rendered in the middle.
// `progress` (0..1) draws an orange arc around the outside (the pooling window).
export default function Orbit({ slots, size = 300, seat = 48, radius, center, progress, lines = false }) {
  const r = radius ?? size / 2 - seat / 2 - (progress != null ? 18 : 6)
  const c = size / 2
  const n = slots.length || 1
  const pts = slots.map((s, i) => {
    const a = (-90 + (360 / n) * i) * (Math.PI / 180)
    return { ...s, x: c + r * Math.cos(a), y: c + r * Math.sin(a) }
  })
  const ringR = size / 2 - 7
  const circ = 2 * Math.PI * ringR
  return (
    <div className="orbit" style={{ width: size, height: size }}>
      {progress != null && (
        <svg className="ring" width={size} height={size} viewBox={`0 0 ${size} ${size}`}>
          <circle cx={c} cy={c} r={ringR} fill="none" stroke="var(--border)" strokeWidth="6" />
          <circle cx={c} cy={c} r={ringR} fill="none" stroke="var(--orange)" strokeWidth="6" strokeLinecap="round"
            strokeDasharray={circ} strokeDashoffset={circ * (1 - Math.max(0, Math.min(1, progress)))}
            style={{ transition: 'stroke-dashoffset 1s linear' }} />
        </svg>
      )}
      {lines && (
        <svg className="orbit-lines" viewBox={`0 0 ${size} ${size}`}>
          {pts.map((p) => <line key={p.key} x1={c} y1={c} x2={p.x} y2={p.y} stroke="var(--orange)" strokeOpacity=".25" strokeDasharray="3 4" />)}
        </svg>
      )}
      {pts.map((p) => (
        <div key={p.key} className={`seat ${p.name ? '' : 'empty'}`} style={{ left: p.x, top: p.y, width: seat, height: seat }}>
          {p.name && (p.badge ? <AvatarWithBadge name={p.name} size={seat} ring={p.ring} badge={p.badge} /> : <Avatar name={p.name} size={seat} ring={p.ring} />)}
        </div>
      ))}
      {center && <div className="orbit-center">{center}</div>}
    </div>
  )
}
