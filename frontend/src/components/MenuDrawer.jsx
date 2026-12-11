import { useNavigate } from 'react-router-dom'
import { useCircle } from '../hooks/useCircle'

// Navigation + demo controls (acting member, theme, reset).
export default function MenuDrawer({ onClose }) {
  const nav = useNavigate()
  const { members, memberId, setMemberId, resetDemo, theme, setTheme, root, mocks } = useCircle()
  const go = (to) => { onClose(); nav(to) }
  return (
    <div className="overlay" onClick={onClose}>
      <div className="drawer" onClick={(e) => e.stopPropagation()}>
        <div className="row between" style={{ marginBottom: 6 }}><h3>Menu</h3><button className="round" onClick={onClose}>✕</button></div>
        <button className="menu-link" onClick={() => go('/')}>🏠 Circle home</button>
        <button className="menu-link" onClick={() => go('/tracking')}>🛵 My order</button>
        <button className="menu-link" onClick={() => go('/impact')}>📈 Impact (student · rider · Swiggy)</button>
        <button className="menu-link" onClick={() => go('/crosssell')}>🛒 Instamart & Dineout</button>
        <div className="stack" style={{ marginTop: 14 }}>
          <div className="eyebrow">Demo controls</div>
          <div className="small muted">Act as member</div>
          <div className="chips">
            {members.map((m) => <button key={m.member_id} className={`chip ${m.member_id === memberId ? 'on' : ''}`} onClick={() => setMemberId(m.member_id)}>{m.name}</button>)}
          </div>
          <div className="chips">
            <button className={`chip ${theme === 'light' ? 'on' : ''}`} onClick={() => setTheme('light')}>☀️ Light</button>
            <button className={`chip ${theme === 'dark' ? 'on' : ''}`} onClick={() => setTheme('dark')}>🌙 Late Night</button>
          </div>
          <div className="small muted">Data: {mocks ? 'bundled mocks' : 'live API'} · MCP: {root?.mcp_mode ?? '…'} · AI: {root?.llm?.effective ?? '…'}</div>
          <button className="btn ghost" onClick={async () => { await resetDemo(); onClose(); nav('/') }}>↺ Reset demo state</button>
          {!mocks && <div className="footer-note">Reset needs the backend started with DEMO_MODE=true.</div>}
        </div>
      </div>
    </div>
  )
}
