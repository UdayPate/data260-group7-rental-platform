// Step 3: two-window live update (spec 13.4) + host dashboard, against the AWS server, headless Chrome.
// Usage: node live-update.mjs <host> <out_dir> <property_id>
import { chromium } from 'playwright-core'
import fs from 'node:fs'

const [HOST, OUT, PID] = process.argv.slice(2)
const BASE = `http://${HOST}`
fs.mkdirSync(OUT, { recursive: true })
const log = []
const say = (s) => { const line = `${new Date().toISOString()}  ${s}`; console.log(line); log.push(line) }

async function api(path, body, token) {
  const r = await fetch(`${BASE}/api${path}`, { method: 'POST', headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) }, body: JSON.stringify(body) })
  return [r.status, await r.json().catch(() => ({}))]
}

// Free nights far in the future (about 11 months out), checked through the real availability endpoint.
const [, alexLogin] = await api('/user/auth/login', { email: 'alex.chen@example.com', password: 'demo1234' })
let checkIn, checkOut
for (let d = 330; d < 400; d += 3) {
  const a = new Date(Date.now() + d * 864e5), b = new Date(Date.now() + (d + 2) * 864e5)
  const [s, body] = await api('/property/properties/availability', { property_id: PID, start_date: a.toISOString().slice(0, 10), end_date: b.toISOString().slice(0, 10) }, alexLogin.token)
  const blocks = body.blocks ?? body.items ?? []
  if (s === 200 && !blocks.some((x) => x.status !== 'available')) { checkIn = a.toISOString().slice(0, 10); checkOut = b.toISOString().slice(0, 10); break }
}
if (!checkIn) throw new Error('no free nights found')
say(`property ${PID}, nights ${checkIn} -> ${checkOut} (2 nights), verified free via /properties/availability`)

const browser = await chromium.launch({ channel: 'chrome', headless: true })
async function loggedIn(email) {
  const ctx = await browser.newContext({ viewport: { width: 1400, height: 1000 } }) // separate context = separate session
  const page = await ctx.newPage()
  page.on('console', (m) => { if (m.text().includes('[availability]')) say(`[${email} console] ${m.text()}`) })
  await page.goto(`${BASE}/login`)
  await page.locator('input[type=email]').fill(email)
  await page.locator('input[type=password]').fill('demo1234')
  await page.locator('form button[type=submit]').click()
  await page.waitForURL((u) => !u.pathname.startsWith('/login'), { timeout: 20000 })
  say(`${email} logged in, landed on ${new URL(page.url()).pathname}`)
  return page
}

const url = `${BASE}/properties/${PID}?check_in=${checkIn}&check_out=${checkOut}&guests=1`
const bookButton = (p) => p.getByRole('button', { name: 'Request to book' })

// Sam: on the listing with the same nights picked
const sam = await loggedIn('sam.rivera@example.com')
await sam.goto(url)
await bookButton(sam).waitFor()
await sam.waitForTimeout(2000) // let the page's WebSocket connect
say(`Sam on ${url}: Request to book enabled = ${await bookButton(sam).isEnabled()}, clash box shown = ${await sam.locator('[data-date-clash]').count() > 0}`)
await sam.screenshot({ path: `${OUT}/1-sam-before.png`, fullPage: true })
const samLoadedAt = Date.now()

// Alex: separate session, books those nights through the real UI
const alex = await loggedIn('alex.chen@example.com')
await alex.goto(url)
await bookButton(alex).waitFor()
const clickedAt = Date.now()
await bookButton(alex).click()
say('Alex clicked Request to book')

// Sam's page, no reload: the clash box must appear and the button must be disabled
await sam.locator('[data-date-clash]').waitFor({ timeout: 30000 })
const shownAt = Date.now()
const clashText = (await sam.locator('[data-date-clash]').innerText()).replace(/\s+/g, ' ')
const samEnabledAfter = await bookButton(sam).isEnabled()
say(`Sam's page (not reloaded; loaded ${((shownAt - samLoadedAt) / 1000).toFixed(1)} s earlier) shows: "${clashText}"`)
say(`Sam: Request to book enabled = ${samEnabledAfter}; from Alex's click to Sam's page showing it: ${shownAt - clickedAt} ms (Playwright wall clock, includes Alex's request round trip)`)
await sam.screenshot({ path: `${OUT}/2-sam-after-no-refresh.png`, fullPage: true })
await alex.waitForTimeout(3000)
say(`Alex's page after booking: ${new URL(alex.url()).pathname}`)
await alex.screenshot({ path: `${OUT}/3-alex-after-booking.png`, fullPage: true })

// Maya: host dashboard
const maya = await loggedIn('maya.ortiz@example.com')
await maya.goto(`${BASE}/dashboards/host`)
await maya.waitForLoadState('networkidle')
await maya.waitForTimeout(3000)
const dash = (await maya.locator('main').innerText()).replace(/\n{2,}/g, '\n')
say(`Maya host dashboard text (first 1500 chars):\n${dash.slice(0, 1500)}`)
await maya.screenshot({ path: `${OUT}/4-maya-host-dashboard.png`, fullPage: true })

await browser.close()
fs.writeFileSync(`${OUT}/live-update-log.txt`, log.join('\n') + '\n')
