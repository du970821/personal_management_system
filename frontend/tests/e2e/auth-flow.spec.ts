import { expect, test } from '@playwright/test'
import crypto from 'node:crypto'
import fs from 'node:fs'
import { URLSearchParams } from 'node:url'

const BASE_URL = (process.env.E2E_BASE_URL || 'https://127.0.0.1:18080').replace(/\/$/, '')
const adminEmail = process.env.E2E_EMAIL || ''
const adminPassword = process.env.E2E_PASSWORD || ''
const secretFile = process.env.E2E_TOTP_SECRET_FILE || ''

function uniqueEmail(prefix: string): string {
  return `e2e-${prefix}-${Date.now()}-${crypto.randomBytes(4).toString('hex')}@example.invalid`
}

function strongPassword(suffix = ''): string {
  return `E2E-Strong-Pass-2026!${suffix}`
}

function readSecret(): string {
  const uri = fs.readFileSync(secretFile, 'utf-8').trim()
  const query = new URLSearchParams(uri.split('?')[1] || '')
  const secret = query.get('secret')
  if (!secret) throw new Error('E2E_TOTP_SECRET_FILE does not contain a secret')
  return secret
}

function totp(secret: string, offset = 0): string {
  const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567'
  let bits = ''
  for (const ch of secret.replace(/=+$/, '').toUpperCase()) {
    const idx = alphabet.indexOf(ch)
    if (idx < 0) throw new Error('invalid base32 secret')
    bits += idx.toString(2).padStart(5, '0')
  }
  const bytes: number[] = []
  for (let i = 0; i + 8 <= bits.length; i += 8) bits.push(parseInt(bits.slice(i, i + 8), 2))
  const counter = Math.floor(Date.now() / 1000 / 30) + offset
  const msg = Buffer.alloc(8)
  msg.writeBigUInt64BE(BigInt(counter))
  const digest = crypto.createHmac('sha1', Buffer.from(bytes)).update(msg).digest()
  const off = digest[digest.length - 1] & 0x0f
  const value = (digest.readUInt32BE(off) & 0x7fffffff) % 1000000
  return value.toString().padStart(6, '0')
}

async function loginPasswordOnly(page: import('@playwright/test').Page, email: string, password: string) {
  await page.goto('/login')
  await page.getByTestId('login-email').fill(email)
  await page.getByTestId('login-password').fill(password)
  await page.getByTestId('login-submit').click()
}

async function registerViaApi(
  request: import('@playwright/test').APIRequestContext,
  email: string,
  password: string,
) {
  const r = await request.post(`${BASE_URL}/api/v1/auth/register`, {
    data: { email, password },
  })
  expect(r.status()).toBe(201)
}

test('register, password-only login, empty space, create a record, and logout', async ({ page }) => {
  const email = uniqueEmail('new')
  const password = strongPassword()
  const brandName = `E2E Brand ${Date.now()}`
  const consoleMessages: string[] = []
  page.on('console', (msg) => consoleMessages.push(msg.text()))

  await page.goto('/login')
  await expect(page.getByTestId('register-link')).toBeVisible()
  await page.getByTestId('register-link').click()
  await expect(page).toHaveURL(/\/register$/)

  await page.getByTestId('register-email').fill(email)
  await page.getByTestId('register-password').fill(password)
  await page.getByTestId('register-confirm').fill(password)
  await page.getByTestId('register-submit').click()

  await expect(page).toHaveURL(/\/login\?.*registered=1/)
  await expect(page.getByTestId('login-email')).toHaveValue(email)
  await expect(page.getByTestId('login-success')).toBeVisible()

  await page.getByTestId('login-password').fill(password)
  await page.getByTestId('login-submit').click()
  await expect(page).not.toHaveURL(/\/login/)
  await expect(page).toHaveURL(/\/$/)
  await expect(page.getByTestId('login-code')).toHaveCount(0)

  const emptyBrands = await page.evaluate(async () => {
    const res = await fetch('/api/v1/brands')
    return res.json()
  })
  expect(emptyBrands.total).toBe(0)

  await page.goto('/wardrobe')
  await page.getByRole('button', { name: '新增品牌' }).click()
  await page.getByLabel('名称').fill(brandName)
  await page.getByRole('button', { name: '保存' }).click()
  await expect(page.getByText(brandName).first()).toBeVisible()

  const storage = await page.evaluate(() => ({
    local: JSON.stringify(localStorage),
    session: JSON.stringify(sessionStorage),
  }))
  expect(storage.local).not.toContain(password)
  expect(storage.session).not.toContain(password)
  expect(page.url()).not.toContain(password)
  expect(consoleMessages.join('\n')).not.toContain(password)

  await page.goto('/settings')
  await page.getByRole('button', { name: '退出登录' }).click()
  await expect(page).toHaveURL(/\/login/)
  await page.goto('/')
  await expect(page).toHaveURL(/\/login/)
})

test('shows clear errors for duplicate email, weak password, and wrong current password', async ({
  page,
  request,
}) => {
  const email = uniqueEmail('errors')
  const password = strongPassword()
  await registerViaApi(request, email, password)

  await page.goto('/register')
  await page.getByTestId('register-email').fill(email)
  await page.getByTestId('register-password').fill(password)
  await page.getByTestId('register-confirm').fill(password)
  await page.getByTestId('register-submit').click()
  await expect(page.getByTestId('register-error')).toContainText('该邮箱已注册')
  await expect(page).toHaveURL(/\/register$/)

  await page.goto('/register')
  await page.getByTestId('register-email').fill(uniqueEmail('weak'))
  await page.getByTestId('register-password').fill('short')
  await page.getByTestId('register-confirm').fill('short')
  await page.getByTestId('register-submit').click()
  await expect(page.getByTestId('register-error')).toContainText('密码长度至少 12 位')
  await expect(page).toHaveURL(/\/register$/)

  await loginPasswordOnly(page, email, password)
  await expect(page).toHaveURL(/\/$/)
  await page.goto('/settings')
  await page.getByTestId('change-password-current').fill('wrong-current-password')
  await page.getByTestId('change-password-new').fill(strongPassword('changed'))
  await page.getByTestId('change-password-confirm').fill(strongPassword('changed'))
  await page.getByTestId('change-password-submit').click()
  await expect(page.getByTestId('change-password-error')).toContainText('当前密码不正确')
  await expect(page).toHaveURL(/\/settings$/)
  await expect(page.getByRole('button', { name: '退出登录' })).toBeVisible()
})

test('changing password revokes the other session and rotates the login password', async ({
  browser,
  request,
}) => {
  const email = uniqueEmail('dual')
  const oldPassword = strongPassword('old')
  const newPassword = strongPassword('new')
  await registerViaApi(request, email, oldPassword)

  const contextA = await browser.newContext({ baseURL: BASE_URL, ignoreHTTPSErrors: true })
  const contextB = await browser.newContext({ baseURL: BASE_URL, ignoreHTTPSErrors: true })
  const pageA = await contextA.newPage()
  const pageB = await contextB.newPage()
  try {
    await loginPasswordOnly(pageA, email, oldPassword)
    await expect(pageA).toHaveURL(/\/$/)
    await loginPasswordOnly(pageB, email, oldPassword)
    await expect(pageB).toHaveURL(/\/$/)

    await pageA.goto('/settings')
    await pageA.getByTestId('change-password-current').fill(oldPassword)
    await pageA.getByTestId('change-password-new').fill(newPassword)
    await pageA.getByTestId('change-password-confirm').fill(newPassword)
    await pageA.getByTestId('change-password-submit').click()
    await expect(pageA.getByTestId('change-password-success')).toContainText('密码已修改')
    await expect(pageA).toHaveURL(/\/settings$/)

    await pageB.goto('/settings')
    await expect(pageB).toHaveURL(/\/login/)

    const contextOld = await browser.newContext({ baseURL: BASE_URL, ignoreHTTPSErrors: true })
    const pageOld = await contextOld.newPage()
    await loginPasswordOnly(pageOld, email, oldPassword)
    await expect(pageOld).toHaveURL(/\/login/)
    await expect(pageOld.getByText('邮箱或密码不正确')).toBeVisible()
    await contextOld.close()

    const contextNew = await browser.newContext({ baseURL: BASE_URL, ignoreHTTPSErrors: true })
    const pageNew = await contextNew.newPage()
    await loginPasswordOnly(pageNew, email, newPassword)
    await expect(pageNew).toHaveURL(/\/$/)
    await contextNew.close()

    await pageA.goto('/settings')
    await expect(pageA).toHaveURL(/\/settings$/)
    const meStatus = await pageA.evaluate(async () => (await fetch('/api/v1/auth/me')).status)
    expect(meStatus).toBe(200)
  } finally {
    await contextA.close()
    await contextB.close()
  }
})

test('admin TOTP login still works and does not see the new account data', async ({
  page,
  browser,
  request,
}) => {
  test.skip(!adminEmail || !adminPassword || !secretFile, 'Set E2E admin credentials to run this E2E')
  const otherEmail = uniqueEmail('other')
  const otherPassword = strongPassword()
  const otherBrand = `E2E Other Brand ${Date.now()}`
  await registerViaApi(request, otherEmail, otherPassword)
  const loginRes = await request.post(`${BASE_URL}/api/v1/auth/login`, {
    data: { email: otherEmail, password: otherPassword },
  })
  expect(loginRes.status()).toBe(200)
  const csrf = (await loginRes.json()).csrf_token
  const brandRes = await request.post(`${BASE_URL}/api/v1/brands`, {
    data: { name: otherBrand },
    headers: { 'X-CSRF-Token': csrf },
  })
  expect(brandRes.status()).toBe(201)

  await page.goto('/login')
  await page.getByTestId('login-email').fill(adminEmail)
  await page.getByTestId('login-password').fill(adminPassword)
  await page.getByTestId('login-submit').click()
  const secret = readSecret()
  let loggedIn = false
  for (const off of [0, 1, -1]) {
    await page.getByTestId('login-code').fill(totp(secret, off))
    await page.getByTestId('login-verify').click()
    try {
      await page.waitForURL((url) => !url.pathname.startsWith('/login'), { timeout: 4000 })
      loggedIn = true
      break
    } catch {
      // try next time step
    }
  }
  expect(loggedIn).toBe(true)
  await page.goto('/wardrobe')
  await expect(page.getByText(otherBrand)).toHaveCount(0)
  const search = await page.evaluate(async (q) => {
    const res = await fetch(`/api/v1/search?q=${encodeURIComponent(q)}`)
    return res.json()
  }, otherBrand)
  expect(search.total).toBe(0)
  const me = await page.evaluate(async () => (await fetch('/api/v1/auth/me')).json())
  expect(me.user.email).toBe(adminEmail)
  expect(me.user.totp_enabled).toBe(true)
})
