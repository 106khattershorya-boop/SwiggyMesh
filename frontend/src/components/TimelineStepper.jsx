export const STAGES = [
  ['placed', 'Placed'],
  ['accepted', 'Accepted'],
  ['preparing', 'Preparing'],
  ['picked_up', 'Picked up'],
  ['delivered_at_gate', 'Delivered at gate'],
]
const hhmm = (iso) => { try { return new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) } catch { return '' } }

export default function TimelineStepper({ current, events = [], gate }) {
  const idx = Math.max(0, STAGES.findIndex(([id]) => id === current))
  const delivered = current === 'delivered_at_gate'
  const at = Object.fromEntries(events.map((e) => [e.stage, e.occurred_at]))
  return (
    <div className="tl">
      {STAGES.map(([id, label], i) => {
        const cls = i < idx || (delivered && i === idx) ? 'done' : i === idx ? 'now' : 'todo'
        return (
          <div key={id} className={`tl-step ${cls}`}>
            <div className="tl-dot">{cls === 'done' ? '✓' : ''}</div>
            <div className="grow">
              <div className="row between">
                <div className="t">{id === 'delivered_at_gate' && gate ? `Delivered at ${gate.replace(/ Gate.*/, '')} gate` : label}</div>
                {cls === 'now' && !delivered && <span className="pill orange">On the way</span>}
              </div>
              <div className="when">{at[id] && cls !== 'todo' ? hhmm(at[id]) : cls === 'todo' ? '—' : ''}</div>
            </div>
          </div>
        )
      })}
    </div>
  )
}
