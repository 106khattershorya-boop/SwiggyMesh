import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useCircle } from '../hooks/useCircle'
import MenuDrawer from './MenuDrawer'

// home: hamburger + location pill + theme toggle (like the reference).
// otherwise: back button + centred title + menu button.
export default function Layout({ title, back, home = false, pill, right, cta, children, note = true }) {
  const nav = useNavigate()
  const { toast, root, theme, setTheme } = useCircle()
  const [menu, setMenu] = useState(false)
  return (
    <div className="shell">
      {toast && <div className={`toast ${toast.isErr ? 'err' : ''}`}>{toast.msg}</div>}
      <header className="topbar">
        {home
          ? <button className="round" aria-label="Menu" onClick={() => setMenu(true)}>☰</button>
          : <button className="round" aria-label="Back" onClick={() => nav(back === true || back == null ? -1 : back)}>‹</button>}
        {home ? <div className="loc-pill"><span className="dot-o" />{pill}</div> : <div className="title">{title}</div>}
        <div className="spacer" />
        {right}
        {home
          ? <button className="round" aria-label="Toggle theme" onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}>{theme === 'dark' ? '☀️' : '🌙'}</button>
          : <button className="round" aria-label="Menu" onClick={() => setMenu(true)}>☰</button>}
      </header>
      <main className="screen">
        {children}
        {note && <div className="footer-note">MCP: {root?.mcp_mode ?? '…'} · AI: {root?.llm?.effective ?? '…'} · Payment split is simulated</div>}
      </main>
      {cta && <div className="cta-bar">{cta}</div>}
      {menu && <MenuDrawer onClose={() => setMenu(false)} />}
    </div>
  )
}
