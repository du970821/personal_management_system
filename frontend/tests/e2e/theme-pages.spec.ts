import { expect, test, type Page } from '@playwright/test'
import crypto from 'node:crypto'

const PASSWORD = 'E2E-Strong-Pass-2026!'

function uniqueEmail(prefix: string): string {
  return `e2e-${prefix}-${Date.now()}-${crypto.randomBytes(4).toString('hex')}@example.invalid`
}

async function loginFresh(page: Page) {
  const email = uniqueEmail('pages')
  // Use page.request so the session cookie is stored in the page's browser context.
  const res = await page.request.post('/api/v1/auth/register', { data: { email, password: PASSWORD } })
  expect(res.status()).toBe(201)
  return email
}

async function setTheme(page: Page, theme: 'light' | 'dark') {
  await page.evaluate((value) => localStorage.setItem('pms.theme', value), theme)
  await page.reload()
  await expect(page.locator('html')).toHaveAttribute('data-theme', theme)
}

const AUTH_ROUTES = [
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
]

test.describe('two-theme pages and shared layout', () => {
  test('desktop sidebar has 236px width, grouped navigation, badges, active state and account area', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 900 })
    const email = await loginFresh(page)
    await page.goto('/')
    const sidebar = page.locator('.sidebar')
    await expect(sidebar).toBeVisible()
    const box = await sidebar.boundingBox()
    expect(box?.width).toBeCloseTo(236, 0)
    for (const group of ['总览', '资产', '日常', '更多']) {
      await expect(sidebar.locator('.app-nav-group-title', { hasText: group })).toBeVisible()
    }
    for (const label of ['仪表盘', '订阅与续费', '物品资产', '文档证件', '保险保单', '待办清单', '密钥保险库', '设置']) {
      await expect(sidebar.getByRole('button', { name: new RegExp(label) })).toBeVisible()
    }
    const current = sidebar.locator('.app-nav-item[aria-current="page"]')
    await expect(current).toHaveCount(1)
    await expect(current).toContainText('仪表盘')
    await expect(sidebar.locator('.account-email')).toHaveText(email)

    const sidebarOverflow = await sidebar.evaluate((el) => ({
      clientWidth: el.clientWidth,
      scrollWidth: el.scrollWidth,
    }))
    expect(sidebarOverflow.scrollWidth).toBeLessThanOrEqual(sidebarOverflow.clientWidth)
    const sidebarBox = await sidebar.boundingBox()
    const accountBox = await sidebar.locator('.account-trigger').boundingBox()
    expect(sidebarBox).not.toBeNull()
    expect(accountBox).not.toBeNull()
    if (sidebarBox && accountBox) {
      expect(accountBox.x + accountBox.width).toBeLessThanOrEqual(sidebarBox.x + sidebarBox.width + 1)
    }
    const emailStyle = await sidebar.locator('.account-email').evaluate((el) => {
      const cs = getComputedStyle(el)
      return { textOverflow: cs.textOverflow, whiteSpace: cs.whiteSpace }
    })
    expect(emailStyle).toEqual({ textOverflow: 'ellipsis', whiteSpace: 'nowrap' })

    await sidebar.getByRole('button', { name: '订阅与续费' }).click()
    await expect(page).toHaveURL(/\/subscriptions/)
    await expect(sidebar.locator('.app-nav-item[aria-current="page"]')).toContainText('订阅与续费')
  })

  test('all authenticated routes follow both themes without default Element Plus blue', async ({ page }) => {
    await loginFresh(page)
    await page.goto('/')
    const errors: string[] = []
    page.on('console', (msg) => {
      if (msg.type() === 'error') errors.push(msg.text())
    })

    for (const theme of ['light', 'dark'] as const) {
      await setTheme(page, theme)
      for (const route of AUTH_ROUTES) {
        await page.goto(route)
        await expect(page.locator('html')).toHaveAttribute('data-theme', theme)
        await expect(page.locator('h1.topbar-title')).toBeVisible()
        const vars = await page.evaluate(() => {
          const style = getComputedStyle(document.documentElement)
          return {
            primary: style.getPropertyValue('--el-color-primary').trim(),
            bg: style.getPropertyValue('--el-bg-color').trim(),
            text: style.getPropertyValue('--el-text-color-primary').trim(),
          }
        })
        expect(vars.primary.toUpperCase()).not.toBe('#409EFF')
        expect(['#4F46E5', '#2DD4BF']).toContain(vars.primary.toUpperCase())
        if (theme === 'light') {
          expect(vars.bg.toUpperCase()).toBe('#FFFFFF')
          expect(vars.text.toUpperCase()).toBe('#0F172A')
        } else {
          expect(vars.bg.toUpperCase()).toBe('#101A2E')
          expect(vars.text.toUpperCase()).toBe('#E7EDF7')
        }
        const visiblePrimaries = await page.locator('.el-button--primary:visible').count()
        expect(visiblePrimaries).toBeLessThanOrEqual(1)
      }
    }
    expect(errors.join('\n')).not.toMatch(/Content Security Policy|Uncaught/i)
  })

  test('dialogs, empty states and messages follow the active theme', async ({ page }) => {
    await loginFresh(page)
    await page.goto('/subscriptions')
    await page.evaluate(() => localStorage.setItem('pms.theme', 'dark'))
    await page.reload()
    await expect(page.getByText('还没有订阅')).toBeVisible()

    await page.getByRole('button', { name: '新增订阅' }).click()
    const dialog = page.locator('.el-dialog')
    await expect(dialog).toBeVisible()
    await expect(dialog.locator('.el-button--primary')).toHaveCount(1)
    const dialogBg = await dialog.evaluate((el) => getComputedStyle(el).backgroundColor)
    expect(dialogBg).not.toBe('rgb(255, 255, 255)')
    await dialog.locator('.el-button--primary').click()
    await expect(page.locator('.el-message')).toBeVisible()
    await dialog.getByRole('button', { name: '取消' }).click()
  })

  test('danger and success button hover text keeps WCAG AA contrast in both themes', async ({ page }) => {
    await page.goto('/login')
    for (const theme of ['light', 'dark'] as const) {
      await setTheme(page, theme)
      await page.evaluate(() => {
        for (const kind of ['danger', 'success']) {
          const btn = document.createElement('button')
          btn.id = `contrast-${kind}`
          btn.type = 'button'
          btn.className = `el-button el-button--${kind}`
          btn.textContent = kind
          btn.style.position = 'fixed'
          btn.style.left = kind === 'danger' ? '8px' : '140px'
          btn.style.top = '8px'
          btn.style.zIndex = '9999'
          btn.style.transition = 'none'
          document.body.appendChild(btn)
        }
      })
      for (const kind of ['danger', 'success']) {
        const button = page.locator(`#contrast-${kind}`)
        await button.hover()
        await page.waitForTimeout(150)
        const ratio = await button.evaluate((el) => {
          const cs = getComputedStyle(el)
          function parse(value: string): [number, number, number] {
            const match = /rgba?\((\d+),\s*(\d+),\s*(\d+)/.exec(value)
            if (!match) throw new Error(`unexpected color ${value}`)
            return [Number(match[1]), Number(match[2]), Number(match[3])]
          }
          function luminance(rgb: [number, number, number]): number {
            const channels = rgb.map((value) => {
              const v = value / 255
              return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4)
            })
            return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]
          }
          const fg = luminance(parse(cs.color))
          const bg = luminance(parse(cs.backgroundColor))
          return (Math.max(fg, bg) + 0.05) / (Math.min(fg, bg) + 0.05)
        })
        expect(ratio, `${theme} ${kind} hover`).toBeGreaterThanOrEqual(4.5)
      }
    }
  })

  test('list pages show a skeleton while loading and clear it afterwards', async ({ page }) => {
    await loginFresh(page)
    await page.route('**/api/v1/subscriptions**', async (route) => {
      await new Promise((resolve) => setTimeout(resolve, 400))
      await route.continue()
    })
    await page.goto('/subscriptions')
    await expect(page.locator('.list-skeleton[aria-busy="true"]')).toBeVisible()
    await expect(page.locator('.list-skeleton')).toHaveCount(0)
  })
})
