// Copies contract/mocks/*.json into src/mocks so Vite can bundle them.
import { cpSync, mkdirSync, existsSync, readdirSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const from = resolve(here, '../../contract/mocks')
const to = resolve(here, '../src/mocks')
if (!existsSync(from)) {
  if (existsSync(to) && readdirSync(to).length) {
    console.log('[sync-mocks] contract/mocks not found; keeping existing src/mocks')
    process.exit(0)
  }
  console.error('[sync-mocks] contract/mocks not found'); process.exit(1)
}
mkdirSync(to, { recursive: true })
cpSync(from, to, { recursive: true })
console.log('[sync-mocks] copied mocks →', to)
