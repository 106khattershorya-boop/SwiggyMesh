import { useEffect, useRef } from 'react'

// Calls `fn` immediately and then every `ms` until `enabled` is false.
// (The backend has no websockets, so tracking and status are polled.)
export function usePolling(fn, ms = 2500, enabled = true) {
  const saved = useRef(fn)
  saved.current = fn
  useEffect(() => {
    if (!enabled) return undefined
    let stop = false
    const tick = async () => { try { await saved.current() } catch { /* surfaced by the caller */ } }
    tick()
    const id = setInterval(() => { if (!stop) tick() }, ms)
    return () => { stop = true; clearInterval(id) }
  }, [ms, enabled])
}
