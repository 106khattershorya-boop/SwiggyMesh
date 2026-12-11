import { useEffect } from 'react'
import Layout from '../components/Layout'
import { useCircle } from '../hooks/useCircle'

const PARTY = { student: ['🎓', 'Students'], rider: ['🛵', 'Riders'], swiggy: ['🟠', 'Swiggy'], planet: ['🌍', 'Planet'] }
const fmt = (line) => line.party === 'planet' ? `${line.amount} kg` : `${line.amount > 0 ? '+' : ''}₹${line.amount}`

export default function Impact() {
  const { econ, loadEconomics } = useCircle()
  useEffect(() => { loadEconomics().catch(() => {}) /* eslint-disable-next-line */ }, [])
  return (
    <Layout title="Impact" back="/">
      {!econ ? <div className="skeleton" style={{ height: 160 }} /> : (
        <>
          <div className="card">
            <div className="small muted">{econ.member_count} students pooling</div>
            <div className="num" style={{ fontSize: 30, color: 'var(--green)' }}>₹{econ.total_saving_per_head ?? econ.saving_per_head} saved / head</div>
            <div className="small muted">{econ.headline}</div>
          </div>
          <div className="card">
            <h3>Cost per head</h3>
            <div className="bar-line"><span className="grow">Ordering solo</span><span className="amt">₹{econ.solo_cost_per_head}</span></div>
            <div className="bar-line"><span className="grow">Pooled</span><span className="amt">₹{econ.pooled_cost_per_head}</span></div>
            <div className="bar-line"><span className="grow">Pool discount</span><span className="amt pos">−₹{econ.student_discount_per_head}</span></div>
          </div>
          <div className="card">
            <h3>Who gains</h3>
            {Object.entries(PARTY).map(([party, [icon, name]]) => (
              <div key={party} style={{ marginBottom: 8 }}>
                <div style={{ fontWeight: 800 }}>{icon} {name}</div>
                {econ.waterfall.filter((l) => l.party === party).map((l, i) => (
                  <div key={i} className="bar-line"><span className="grow small">{l.label}</span><span className={`amt ${l.amount >= 0 ? 'pos' : ''}`}>{fmt(l)}</span></div>
                ))}
              </div>
            ))}
            <div className="small muted">Rider earns ₹{econ.rider_pooled_hourly}/h pooled vs ₹{econ.rider_solo_hourly}/h on single-order trips.</div>
          </div>
          {econ.inputs_are_assumed && (
            <div className="card">
              <span className="pill sim">Assumed inputs</span>
              <p className="small muted" style={{ marginBottom: 6 }}>These constants are placeholders until the one-floor pooling experiment gives measured values:</p>
              <div className="small muted">{Object.entries(econ.assumptions).map(([k, v]) => `${k.replaceAll('_', ' ')}: ${v}`).join(' · ')}</div>
            </div>
          )}
        </>
      )}
    </Layout>
  )
}
