// End-to-end smoke test of the whole hero journey through the real React app.
//   npm test                         -> runs against the bundled mocks (no backend)
//   LIVE_API=http://localhost:8000 npm test   -> also runs against a backend started with DEMO_MODE=true
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'

async function boot(env) {
  vi.resetModules()
  vi.unstubAllEnvs()
  for (const [k, v] of Object.entries(env)) vi.stubEnv(k, v)
  window.location.hash = '#/'
  const { default: App } = await import('./App.jsx')
  render(<App />)
}
const click = async (re) => fireEvent.click(await screen.findByText(re, {}, { timeout: 15000 }))
const see = (re) => screen.findByText(re, {}, { timeout: 15000 })

async function journey() {
  await see(/Window (closes in|is open)/)
  await click(/You're in · See proposal/)
  await see(/TOP MATCH/)
  await see(/per head/)
  await click(/^Vote Yes$/)
  await see(/Everyone's votes/)
  await click(/Demo: all vote/)
  await click(/Merge with nearby circle/)
  await see(/saved!/)
  await click(/View Group Basket/)
  await see(/Order total/)
  await click(/Place order/)
  await see(/Everyone paid/)
}

async function alternative() {
  await see(/Window (closes in|is open)/)
  await click(/You're in · See proposal/)
  await see(/TOP MATCH/)
  const first = document.querySelector('.card h2').textContent
  await click(/Alternative option/)
  await see(/Full menu/)
  await click(/^Switch to /)
  await waitFor(() => expect(document.querySelector('.card h2').textContent).not.toBe(first), { timeout: 15000 })
}

afterEach(cleanup)

describe('mock data', () => {
  const env = { VITE_USE_MOCKS: 'true' }
  it('hero journey: home → proposal → votes → pool → basket → tracking', async () => { await boot(env); await journey() })
  it('alternative opens its menu and can be switched to', async () => { await boot(env); await alternative() })
  it('view menu shows the recommended restaurant with picked items', async () => {
    await boot(env)
    await see(/Window (closes in|is open)/)
    await click(/You're in · See proposal/)
    await see(/TOP MATCH/)
    await click(/^View Menu$/)
    await see(/Picked for your circle/)
    await see(/Full menu/)
  })
})

const LIVE = process.env.LIVE_API
;(LIVE ? describe : describe.skip)('live backend (DEMO_MODE=true)', () => {
  const env = { VITE_USE_MOCKS: 'false', VITE_API_URL: LIVE || 'http://localhost:8000' }
  it('hero journey', async () => {
    await fetch(`${env.VITE_API_URL}/dev/reset`, { method: 'POST' })
    await boot(env); await journey()
  })
  it('alternative → menu → switch', async () => {
    await fetch(`${env.VITE_API_URL}/dev/reset`, { method: 'POST' })
    await boot(env); await alternative()
  })
})
