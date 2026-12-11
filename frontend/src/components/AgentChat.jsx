import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { CIRCLE_ID } from '../api/client'
import { ordersApi } from '../api/orders'
import { useCircle } from '../hooks/useCircle'

// Optional conversational path: POST /circles/{id}/agent, history passed back.
export default function AgentChat({ onClose }) {
  const nav = useNavigate()
  const { memberId, root, refreshStatus } = useCircle()
  const [hasProposal, setHasProposal] = useState(false)
  const [history, setHistory] = useState([])
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState(null)
  const end = useRef(null)
  useEffect(() => { end.current?.scrollIntoView({ behavior: 'smooth' }) }, [history, busy])
  const stub = root?.llm?.effective !== 'live'

  const send = async () => {
    const message = text.trim()
    if (!message || busy) return
    setText(''); setBusy(true); setErr(null)
    setHistory((h) => [...h, { role: 'user', content: message }])
    try {
      const out = await ordersApi.agentTurn(CIRCLE_ID, { member_id: memberId, message, history })
      setHistory(out.history?.length ? out.history : (h) => [...h, { role: 'assistant', content: out.reply }])
      setHasProposal(!!out.proposal && out.proposal.status !== 'no_fit')
      refreshStatus().catch(() => {})
    } catch (e) { setErr(e.message) } finally { setBusy(false) }
  }
  return (
    <div className="overlay" onClick={onClose}>
      <div className="drawer" onClick={(e) => e.stopPropagation()}>
        <div className="row between" style={{ marginBottom: 8 }}>
          <h3 style={{ margin: 0 }}>Ask the agent</h3>
          <span className={`pill ${stub ? 'sim' : 'live'}`}>{stub ? '◌ Canned replies (stub LLM)' : '● Live AI'}</span>
        </div>
        <p className="muted small" style={{ marginTop: 0 }}>Try: “veg, under 150, food by 10:45”</p>
        <div className="stack" style={{ minHeight: 120 }}>
          {history.map((m, i) => <div key={i} className={`bubble ${m.role}`}>{m.content}</div>)}
          {busy && <div className="bubble assistant muted">Thinking…</div>}
          {err && <div className="small warn">{err}</div>}
          <div ref={end} />
        </div>
        {hasProposal && <button className="btn soft" style={{ marginTop: 8 }} onClick={() => { onClose(); nav('/proposal') }}>See the proposal →</button>}
        <div className="row" style={{ marginTop: 10 }}>
          <input className="text-input" value={text} placeholder="Type your request…"
            onChange={(e) => setText(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && send()} />
          <button className="btn small" disabled={busy || !text.trim()} onClick={send}>Send</button>
        </div>
      </div>
    </div>
  )
}
