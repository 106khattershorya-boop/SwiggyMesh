// Fetch wrapper + the mocks/real switch. Errors use the backend's ErrorBody
// envelope: { error: { code, message } }.
// On a phone, "localhost" means the phone itself. If the page was opened via the
// laptop's LAN address (http://192.168.x.x:5173) while VITE_API_URL says
// localhost, talk to the same host on the API's port instead.
function resolveApiUrl() {
  const configured = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/$/, '')
  try {
    const u = new URL(configured)
    const local = ['localhost', '127.0.0.1'].includes(u.hostname)
    const pageHost = window.location.hostname
    if (local && pageHost && !['localhost', '127.0.0.1'].includes(pageHost)) {
      u.hostname = pageHost
      return u.toString().replace(/\/$/, '')
    }
  } catch { /* fall through */ }
  return configured
}
export const API_URL = resolveApiUrl()
export const USE_MOCKS = String(import.meta.env.VITE_USE_MOCKS || 'false') === 'true'
export const CIRCLE_ID = import.meta.env.VITE_CIRCLE_ID || 'c_h1_late_night'
export const DEFAULT_MEMBER = import.meta.env.VITE_DEFAULT_MEMBER || 'u1'

export class ApiError extends Error {
  constructor(message, code, status) {
    super(message)
    this.code = code
    this.status = status
  }
}

export async function request(path, { method = 'GET', body } = {}) {
  let res
  try {
    res = await fetch(API_URL + path, {
      method,
      headers: body ? { 'Content-Type': 'application/json' } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    })
  } catch {
    throw new ApiError(`Can't reach the server at ${API_URL}. Is the backend running?`, 'network', 0)
  }
  let data = null
  try { data = await res.json() } catch { /* empty body */ }
  if (!res.ok) {
    const e = data?.error || {}
    const detail = typeof data?.detail === 'string' ? data.detail : null
    throw new ApiError(e.message || detail || `Request failed (${res.status})`, e.code || 'error', res.status)
  }
  return data
}
