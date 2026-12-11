// Honesty pill: says whether a step used real Swiggy calls or was simulated.
export default function ModePill({ mode, label }) {
  if (!mode) return null
  const live = mode === 'live'
  return <span className={`pill ${live ? 'live' : 'sim'}`}>{live ? '● Live' : 'Simulated'}{label ? ` · ${label}` : ''}</span>
}
