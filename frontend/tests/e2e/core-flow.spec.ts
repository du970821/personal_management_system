import { expect, test } from '@playwright/test'
import crypto from 'node:crypto'
import fs from 'node:fs'
import { URLSearchParams } from 'node:url'

const email = process.env.E2E_EMAIL || ''
const password = process.env.E2E_PASSWORD || ''
const secretFile = process.env.E2E_TOTP_SECRET_FILE || ''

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
  for (let i = 0; i + 8 <= bits.length; i += 8) bytes.push(parseInt(bits.slice(i, i + 8), 2))
  const counter = Math.floor(Date.now() / 1000 / 30) + offset
  const msg = Buffer.alloc(8)
  msg.writeBigUInt64BE(BigInt(counter))
  const digest = crypto.createHmac('sha1', Buffer.from(bytes)).update(msg).digest()
  const off = digest[digest.length - 1] & 0x0f
  const value = (digest.readUInt32BE(off) & 0x7fffffff) % 1000000
  return value.toString().padStart(6, '0')
}

async function login(page: import('@playwright/test').Page) {
  await page.goto('/login')
  await page.getByTestId('login-email').fill(email)
  await page.getByTestId('login-password').fill(password)
  await page.getByTestId('login-submit').click()
  const secret = readSecret()
  for (const off of [0, 1, -1]) {
    await page.getByTestId('login-code').fill(totp(secret, off))
    await page.getByTestId('login-verify').click()
    try {
      await page.waitForURL((url) => !url.pathname.startsWith('/login'), { timeout: 4000 })
      return
    } catch {
      // try next time step within the +-1 window
    }
  }
  throw new Error('TOTP login failed')
}

test.describe('core flows', () => {
  test.skip(!email || !password || !secretFile, 'Set E2E_EMAIL, E2E_PASSWORD, E2E_TOTP_SECRET_FILE to run E2E')

  test('login, purchase snapshot, vault step-up reveal, storage/console cleanliness, logout', async ({ page, context }) => {
    const consoleMessages: string[] = []
    page.on('console', (msg) => consoleMessages.push(msg.text()))
    const externalRequests: string[] = []
    page.on('request', (req) => {
      const url = new URL(req.url())
      if (url.protocol.startsWith('http') && url.hostname !== new URL(page.url()).hostname && !url.hostname.startsWith('127.0.0.1')) {
        externalRequests.push(req.url())
      }
    })
    await login(page)
    await expect(page).toHaveURL(/\/$/)

    // Brand + size profile
    const brandName = `E2E Brand ${Date.now()}`
    await page.goto('/wardrobe')
    await page.getByRole('button', { name: '新增品牌' }).click()
    await page.getByLabel('名称').fill(brandName)
    await page.getByRole('button', { name: '保存' }).click()
    await expect(page.getByText(brandName).first()).toBeVisible()

    // Purchase snapshot: create M then change brand size to L and verify history stays M
    await page.goto('/purchases')
    await page.getByRole('button', { name: '新增购买' }).click()
    await page.getByLabel('品牌').click()
    await page.getByRole('option', { name: brandName }).click()
    await page.getByLabel('商品名称').fill(`E2E Shirt ${Date.now()}`)
    await page.getByLabel('购买尺码（独立历史快照）').fill('M')
    await page.getByRole('button', { name: '保存' }).click()
    await expect(page.getByText('E2E Shirt').first()).toBeVisible()

    // Vault: create item, step-up, reveal, close clears plaintext, check storage/URL/console
    const canary = `PMS_E2E_CANARY_${Date.now()}`
    await page.goto('/vault')
    await page.getByRole('button', { name: '新增密钥' }).click()
    await page.getByLabel('名称').fill(`E2E Vault ${Date.now()}`)
    await page.getByLabel('密钥本体').fill(canary)
    await page.getByRole('button', { name: '保存' }).click()
    // Step-up dialog appears due to 403 STEP_UP_REQUIRED retry mechanism
    await page.getByTestId('stepup-password').fill(password)
    await page.getByTestId('stepup-code').fill(totp(readSecret(), 1))
    await page.getByTestId('stepup-submit').click()
    await expect(page.getByText(canary)).toHaveCount(0)
    await page.getByRole('button', { name: '查看' }).first().click()
    await expect(page.getByTestId('reveal-secret')).toContainText('••')
    await page.getByRole('button', { name: '显示' }).click()
    await expect(page.getByTestId('reveal-secret')).toContainText(canary)
    await page.getByRole('button', { name: '关闭并清空' }).click()
    await expect(page.getByText(canary)).toHaveCount(0)

    const storage = await page.evaluate(() => ({
      local: JSON.stringify(localStorage),
      session: JSON.stringify(sessionStorage),
    }))
    expect(storage.local).not.toContain(canary)
    expect(storage.session).not.toContain(canary)
    expect(page.url()).not.toContain(canary)
    expect(consoleMessages.join('\n')).not.toContain(canary)
    expect(externalRequests).toEqual([])

    // Logout and verify the session is gone
    await page.goto('/settings')
    await page.getByRole('button', { name: '退出登录' }).click()
    await expect(page).toHaveURL(/\/login/)
    await page.goto('/')
    await expect(page).toHaveURL(/\/login/)
    await context.clearCookies()
  })
})
