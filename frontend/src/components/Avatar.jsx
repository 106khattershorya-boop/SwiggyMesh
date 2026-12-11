// Cartoon avatar generated from a name: skin, hair style/colour, shirt and
// background are picked deterministically, so each member always looks the same.
const SKIN = ['#f6d3b0', '#e8b98f', '#d19a6a', '#a8714a', '#7b4b2e']
const HAIR = ['#2b1d14', '#4a2c17', '#1a1a1a', '#7a4a21', '#a3562a']
const SHIRT = ['#ff7a33', '#4aa3ff', '#7c5cff', '#2bb673', '#ff5d8f', '#f5a300']
const BG = ['#ffe3cf', '#dcefff', '#e8e0ff', '#d9f5e8', '#ffe0ea', '#fff0c9']

function hash(str) {
  let h = 2166136261
  for (let i = 0; i < str.length; i++) { h ^= str.charCodeAt(i); h = Math.imul(h, 16777619) }
  return Math.abs(h)
}

export default function Avatar({ name = '?', size = 48, ring, className = '' }) {
  const h = hash(name)
  const skin = SKIN[h % SKIN.length]
  const hair = HAIR[(h >> 3) % HAIR.length]
  const shirt = SHIRT[(h >> 5) % SHIRT.length]
  const bg = BG[(h >> 7) % BG.length]
  const style = (h >> 9) % 4
  return (
    <svg className={`avatar ${ring ? `ring-${ring}` : ''} ${className}`} width={size} height={size} viewBox="0 0 64 64" role="img" aria-label={name}>
      <circle cx="32" cy="32" r="32" fill={bg} />
      {style === 1 && <><rect x="16" y="24" width="8" height="26" rx="4" fill={hair} /><rect x="40" y="24" width="8" height="26" rx="4" fill={hair} /></>}
      <path d="M8 66 Q8 47 32 47 Q56 47 56 66 Z" fill={shirt} />
      <rect x="28" y="38" width="8" height="11" rx="3" fill={skin} />
      <circle cx="32" cy="30" r="13" fill={skin} />
      {style === 2 && <circle cx="32" cy="13" r="6" fill={hair} />}
      {style === 3 ? (
        <g fill={hair}><circle cx="22" cy="21" r="6" /><circle cx="32" cy="17" r="7" /><circle cx="42" cy="21" r="6" /><circle cx="19" cy="28" r="4" /><circle cx="45" cy="28" r="4" /></g>
      ) : (
        <path d="M19 29 Q18 13 32 13.5 Q46 13 45 29 Q41 20.5 32 20.5 Q23 20.5 19 29 Z" fill={hair} />
      )}
      <circle cx="27" cy="31.5" r="1.7" fill="#2b1d14" /><circle cx="37" cy="31.5" r="1.7" fill="#2b1d14" />
      <path d="M28 36.5 Q32 40 36 36.5" stroke="#2b1d14" strokeWidth="1.6" fill="none" strokeLinecap="round" />
    </svg>
  )
}

export function AvatarWithBadge({ name, size = 48, ring, badge }) {
  return (
    <div style={{ position: 'relative', width: size, height: size }}>
      <Avatar name={name} size={size} ring={ring} />
      {badge && <span className="av-badge">{badge}</span>}
    </div>
  )
}
