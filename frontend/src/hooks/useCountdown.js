import { useEffect, useState } from 'react'

// Seconds until the pooling window closes, based on the SERVER clock
// (offset = server_time − browser time), so a phone with a wrong clock is fine.
export function useCountdown(closesAt, clockOffset = 0) {
  const [now, setNow] = useState(Date.now())
  useEffect(() => { const id = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(id) }, [])
  if (!closesAt) return null
  return Math.floor((Date.parse(closesAt) - (now + clockOffset)) / 1000)
}

export const fmtClock = (sec) => {
  const s = Math.max(0, sec)
  return `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`
}
