import { expect, test } from '@playwright/test'
import crypto from 'node:crypto'

const PASSWORD = 'E2E-Strong-Pass-2026!'
const ROUTES = [
  '/',
  '/subscriptions',
  '/assets',
  '/documents',
  '/insurance',
  '/todos',
  '/vault',
  '/settings',
  '/notifications',
  '/search',
  '/favorites',
  '/wardrobe',
  '/purchases',
  '/wishlist',
  '/login',
  '/register',
]

function uniqueEmail(): string {
  return `e2e-mobile-${Date.now()}-${crypto.randomBytes(4).toString('hex')}@example.invalid`
}

test.describe('responsive layout and touch targets', () => {
  test('mobile viewports have no page-level horizontal overflow across main routes', async ({ page }) => {
    const email = uniqueEmail()
    const res = await page.request.post('/api/v1/auth/register', { data: { email, password: PASSWORD } })
    expect(res.status()).toBe(201)

    for (const viewport of [
      { width: 375, height: 812 },
      { width: 414, height: 896 },
      { width: 767, height: 900 },
    ]) {
      await page.setViewportSize(viewport)
      for (const route of ROUTES) {
        await page.goto(route)
        await page.waitForLoadState('networkidle').catch(() => undefined)
        const overflow = await page.evaluate(() => ({
          scrollWidth: document.documentElement.scrollWidth,
          innerWidth: window.innerWidth,
        }))
        expect(overflow.scrollWidth, `${route} @${viewport.width}px`).toBeLessThanOrEqual(
          overflow.innerWidth + 1,
        )
      }
    }
  })

  test('sidebar becomes a drawer under 1000px and closes after navigation', async ({ page }) => {
    const email = uniqueEmail()
    const res = await page.request.post('/api/v1/auth/register', { data: { email, password: PASSWORD } })
    expect(res.status()).toBe(201)
    await page.setViewportSize({ width: 900, height: 900 })
    await page.goto('/')
    await expect(page.locator('.sidebar')).toBeHidden()
    const menu = page.getByRole('button', { name: '打开导航菜单' })
    await expect(menu).toBeVisible()
    await menu.click()
    const drawer = page.getByRole('dialog', { name: '导航' })
    await expect(drawer).toBeVisible()
    await expect(drawer.locator('.app-nav-item')).toHaveCount(14)
    const itemBox = await drawer.locator('.app-nav-item').first().boundingBox()
    expect(itemBox?.height ?? 0).toBeGreaterThanOrEqual(44)
    await expect(drawer.locator('.account-email')).toBeVisible()
    await drawer.getByRole('button', { name: '待办清单' }).click()
    await expect(page).toHaveURL(/\/todos/)
    await expect(page.locator('.nav-drawer')).toBeHidden()
  })

  test('touch targets are at least 40px and inputs use 16px on mobile', async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 812 })
    await page.goto('/login')
    await expect(page.getByTestId('login-email')).toBeVisible()
    for (const selector of [
      '[data-testid="login-submit"]',
      '[data-testid="theme-toggle"]',
      '[data-testid="login-password"]',
      '[data-testid="register-link"]',
    ]) {
      const box = await page.locator(selector).boundingBox()
      const height =
        selector === '[data-testid="login-password"]'
          ? await page
              .locator(selector)
              .evaluate((el) => el.closest('.el-input')?.getBoundingClientRect().height ?? 0)
          : box?.height ?? 0
      expect(height, selector).toBeGreaterThanOrEqual(40)
    }
    const loginFont = await page
      .getByTestId('login-email')
      .evaluate((el) => parseFloat(getComputedStyle(el).fontSize))
    expect(loginFont).toBeGreaterThanOrEqual(16)

    await page.goto('/register')
    const registerFont = await page
      .getByTestId('register-email')
      .evaluate((el) => parseFloat(getComputedStyle(el).fontSize))
    expect(registerFont).toBeGreaterThanOrEqual(16)

    const email = uniqueEmail()
    const res = await page.request.post('/api/v1/auth/register', { data: { email, password: PASSWORD } })
    expect(res.status()).toBe(201)
    await page.goto('/')
    for (const selector of [
      '[data-testid="quick-add"]',
      '[data-testid="theme-toggle"]',
      '[data-testid="notify-bell"]',
      '[aria-label="打开导航菜单"]',
    ]) {
      const box = await page.locator(selector).boundingBox()
      expect(box?.height ?? 0, selector).toBeGreaterThanOrEqual(40)
    }
    const quick = await page.locator('[data-testid="quick-add"]').boundingBox()
    expect(quick?.width ?? 0).toBeGreaterThanOrEqual(40)
    const searchFont = await page
      .locator('.search-field input')
      .evaluate((el) => parseFloat(getComputedStyle(el).fontSize))
    expect(searchFont).toBeGreaterThanOrEqual(16)
    const searchBox = await page.locator('.search-field').boundingBox()
    expect(searchBox?.height ?? 0).toBeGreaterThanOrEqual(40)

    await page.getByRole('button', { name: '打开导航菜单' }).click()
    const drawerItem = page.locator('.nav-drawer .app-nav-item').first()
    await expect(drawerItem).toBeVisible()
    const drawerBox = await drawerItem.boundingBox()
    expect(drawerBox?.height ?? 0).toBeGreaterThanOrEqual(44)
    const check = page.locator('.nav-drawer .account-trigger')
    const checkBox = await check.boundingBox()
    expect(checkBox?.height ?? 0).toBeGreaterThanOrEqual(40)
  })

  test('dialog fits the mobile viewport', async ({ page }) => {
    const email = uniqueEmail()
    const res = await page.request.post('/api/v1/auth/register', { data: { email, password: PASSWORD } })
    expect(res.status()).toBe(201)
    await page.setViewportSize({ width: 375, height: 812 })
    await page.goto('/subscriptions')
    await page.getByRole('button', { name: '新增订阅' }).click()
    const dialog = page.locator('.el-dialog')
    await expect(dialog).toBeVisible()
    const box = await dialog.boundingBox()
    expect((box?.width ?? 0)).toBeLessThanOrEqual(375 - 24 + 1)
    expect((box?.height ?? 0)).toBeLessThanOrEqual(812 * 0.9 + 2)
  })
})
