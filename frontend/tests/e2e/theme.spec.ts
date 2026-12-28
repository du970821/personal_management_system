import { expect, test } from '@playwright/test'
import crypto from 'node:crypto'

function uniqueEmail(prefix: string): string {
  return `e2e-${prefix}-${Date.now()}-${crypto.randomBytes(4).toString('hex')}@example.invalid`
}

const PASSWORD = 'E2E-Strong-Pass-2026!'

async function registerFresh(request: import('@playwright/test').APIRequestContext, email: string) {
  const res = await request.post('/api/v1/auth/register', { data: { email, password: PASSWORD } })
  expect(res.status()).toBe(201)
  return res.json()
}

test.describe('theme switching and persistence', () => {
  test('first visit follows prefers-color-scheme without writing localStorage', async ({ page }) => {
    await page.emulateMedia({ colorScheme: 'dark' })
    await page.goto('/login')
    await page.evaluate(() => localStorage.clear())
    await page.reload()
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
    expect(await page.evaluate(() => localStorage.getItem('pms.theme'))).toBeNull()
    const bg = await page.evaluate(() => getComputedStyle(document.documentElement).backgroundColor)
    expect(bg).toBe('rgb(7, 12, 24)')

    await page.emulateMedia({ colorScheme: 'light' })
    await page.reload()
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'light')
    expect(await page.evaluate(() => localStorage.getItem('pms.theme'))).toBeNull()
  })

  test('login page toggle updates DOM, storage and aria-label, and survives reload', async ({ page }) => {
    await page.goto('/login')
    await page.evaluate(() => localStorage.clear())
    await page.reload()
    const toggle = page.getByTestId('theme-toggle')
    await expect(toggle).toBeVisible()
    const before = await page.locator('html').getAttribute('data-theme')
    await toggle.click()
    const after = await page.locator('html').getAttribute('data-theme')
    expect(after).not.toBe(before)
    expect(await page.evaluate(() => localStorage.getItem('pms.theme'))).toBe(after)
    const label = after === 'dark' ? '切换到浅色主题' : '切换到深色主题'
    await expect(toggle).toHaveAttribute('aria-label', label)
    await page.reload()
    await expect(page.locator('html')).toHaveAttribute('data-theme', after ?? 'light')
    await expect(page.getByTestId('theme-toggle')).toHaveAttribute('aria-label', label)
  })

  test('manual preference overrides system and system mode follows live changes', async ({ page }) => {
    await page.emulateMedia({ colorScheme: 'dark' })
    await page.goto('/login')
    await page.evaluate(() => localStorage.setItem('pms.theme', 'light'))
    await page.reload()
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'light')

    await page.evaluate(() => localStorage.setItem('pms.theme', 'dark'))
    await page.emulateMedia({ colorScheme: 'light' })
    await page.reload()
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')

    await page.evaluate(() => localStorage.setItem('pms.theme', 'system'))
    await page.reload()
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'light')
    await page.emulateMedia({ colorScheme: 'dark' })
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
  })

  test('settings appearance selector persists and survives logout', async ({ page }) => {
    const email = uniqueEmail('appearance')
    await registerFresh(page.request, email)
    await page.goto('/settings')
    await expect(page.locator('html')).toHaveAttribute('data-theme', /light|dark/)
    await page.getByTestId('theme-pref-dark').click()
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
    expect(await page.evaluate(() => localStorage.getItem('pms.theme'))).toBe('dark')
    await expect(page.getByTestId('theme-pref-dark')).toHaveAttribute('aria-checked', 'true')
    await expect(page.getByTestId('theme-current')).toContainText('当前：深色')

    await page.getByTestId('theme-pref-system').click()
    expect(await page.evaluate(() => localStorage.getItem('pms.theme'))).toBe('system')
    await expect(page.getByTestId('theme-pref-system')).toHaveAttribute('aria-checked', 'true')

    await page.getByTestId('theme-pref-light').click()
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'light')
    await page.getByRole('button', { name: '退出登录' }).click()
    await expect(page).toHaveURL(/\/login/)
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'light')
    expect(await page.evaluate(() => localStorage.getItem('pms.theme'))).toBe('light')
  })

  test('404 and register pages expose the theme toggle', async ({ page }) => {
    await page.goto('/this-route-does-not-exist')
    await expect(page.getByTestId('theme-toggle')).toBeVisible()
    await page.goto('/register')
    await expect(page.getByTestId('theme-toggle')).toBeVisible()
  })

  test('theme is applied before app modules load, without a white flash or CSP violation', async ({ page }) => {
    const errors: string[] = []
    page.on('console', (msg) => {
      if (msg.type() === 'error') errors.push(msg.text())
    })
    await page.addInitScript(() => localStorage.setItem('pms.theme', 'dark'))
    await page.route('**/assets/*.js', async (route) => {
      await new Promise((resolve) => setTimeout(resolve, 400))
      await route.continue()
    })
    await page.goto('/login', { waitUntil: 'domcontentloaded' })
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
    const state = await page.evaluate(() => ({
      colorScheme: getComputedStyle(document.documentElement).colorScheme,
      htmlBg: getComputedStyle(document.documentElement).backgroundColor,
      bodyBg: getComputedStyle(document.body).backgroundColor,
    }))
    expect(state.colorScheme).toContain('dark')
    expect(state.htmlBg).not.toBe('rgb(255, 255, 255)')
    expect(state.bodyBg).not.toBe('rgb(255, 255, 255)')
    expect(errors.join('\n')).not.toMatch(/Content Security Policy|CSP/i)
  })
})
