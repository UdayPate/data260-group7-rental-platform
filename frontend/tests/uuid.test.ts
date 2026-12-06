// newUuid() must give a real version-4 UUID on plain-http pages too, where crypto.randomUUID is missing.
// Run: npm test (Node's built-in test runner; Node 22 runs this TypeScript file directly).
import assert from 'node:assert/strict'
import { afterEach, test } from 'node:test'
import { newUuid } from '../src/api/uuid.ts'

// 8-4-4-4-12 hex digits, version digit 4, variant digit 8, 9, a or b.
const V4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/

// Hide randomUUID the way a plain-http page does (getRandomValues stays available).
function withoutRandomUUID() {
  Object.defineProperty(globalThis.crypto, 'randomUUID', { value: undefined, configurable: true })
}

afterEach(() => {
  delete (globalThis.crypto as { randomUUID?: unknown }).randomUUID // back to the real one
})

test('fallback (no crypto.randomUUID): a valid version-4 UUID', () => {
  withoutRandomUUID()
  assert.equal(typeof crypto.randomUUID, 'undefined')
  for (let i = 0; i < 1000; i++) assert.match(newUuid(), V4)
})

test('fallback: no repeats in 10,000 ids', () => {
  withoutRandomUUID()
  const ids = new Set(Array.from({ length: 10_000 }, () => newUuid()))
  assert.equal(ids.size, 10_000)
})

test('secure pages: uses crypto.randomUUID', () => {
  assert.equal(typeof crypto.randomUUID, 'function')
  assert.match(newUuid(), V4)
})
