// Small inline illustrations (no external images).
export function Scooter({ width = 150 }) {
  return (
    <svg className="rider-art" width={width} viewBox="0 0 160 110" role="img" aria-label="Delivery rider on a scooter">
      <ellipse cx="80" cy="102" rx="62" ry="5" fill="#000" opacity=".08" />
      <circle cx="34" cy="86" r="16" fill="#2b2420" /><circle cx="34" cy="86" r="7" fill="#e9ddd3" />
      <circle cx="124" cy="86" r="16" fill="#2b2420" /><circle cx="124" cy="86" r="7" fill="#e9ddd3" />
      <path d="M34 86 L58 62 L108 62 L124 86" fill="none" stroke="#ff5200" strokeWidth="9" strokeLinecap="round" strokeLinejoin="round" />
      <rect x="52" y="52" width="46" height="14" rx="7" fill="#ff5200" />
      <rect x="6" y="38" width="42" height="34" rx="6" fill="#ff7a33" /><text x="27" y="60" fontSize="13" fontWeight="800" fill="#fff" textAnchor="middle">🍔</text>
      <path d="M108 62 L116 36 L128 36" fill="none" stroke="#2b2420" strokeWidth="5" strokeLinecap="round" strokeLinejoin="round" />
      <circle cx="84" cy="26" r="10" fill="#f0c39d" /><path d="M74 24 Q84 10 95 24Z" fill="#ff5200" />
      <path d="M70 62 L78 36 Q84 32 92 36 L96 62Z" fill="#ff5200" />
      <path d="M92 44 L112 40" stroke="#f0c39d" strokeWidth="6" strokeLinecap="round" />
    </svg>
  )
}

export function Plate({ size = 92, hue = 0 }) {
  const c = ['#ffb36b', '#9ad37a', '#ff8a8a', '#ffd166'][hue % 4]
  return (
    <svg width={size} height={size} viewBox="0 0 92 92" aria-hidden="true">
      <circle cx="46" cy="46" r="40" fill="#fff" stroke="#f1dccb" strokeWidth="3" />
      <circle cx="46" cy="46" r="30" fill="#fff4ea" />
      <circle cx="36" cy="40" r="11" fill={c} /><circle cx="54" cy="38" r="9" fill="#ff7a33" />
      <circle cx="46" cy="56" r="10" fill="#ffd166" /><circle cx="58" cy="54" r="5" fill="#4caf50" />
      <circle cx="30" cy="54" r="5" fill="#e5484d" />
    </svg>
  )
}
