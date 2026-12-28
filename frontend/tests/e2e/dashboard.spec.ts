import { expect, test, type APIRequestContext, type Page } from '@playwright/test'
import crypto from 'node:crypto'

const PASSWORD = 'E2E-Strong-Pass-2026!'

function uniqueEmail(prefix: string): string {
  return `e2e-${prefix}-${Date.now()}-${crypto.randomBytes(4).toString('hex')}@example.invalid`
}

function dateAfter(days: number): string {
  return new Date(Date.now() + days * 86400000).toISOString().slice(0, 10)
}

async function registerUser(request: APIRequestContext, prefix: string) {
  const email = uniqueEmail(prefix)
  const res = await request.post('/api/v1/auth/register', { data: { email, password: PASSWORD } })
  expect(res.status()).toBe(201)
  const body = await res.json()
  return { email, csrf: body.csrf_token as string }
}

async function apiCreate(
  request: APIRequestContext,
  csrf: string,
  path: string,
  data: Record<string, unknown>,
) {
  const res = await request.post(`/api/v1${path}`, {
    data,
    headers: { 'X-CSRF-Token': csrf },
  })
  expect(res.status(), `${path} -> ${res.status()}`).toBeLessThan(300)
  return res.json()
}

async function createVaultItemViaUi(page: Page, name: string, secret: string) {
  await page.goto('/vault')
  await page.getByRole('button', { name: '新增密钥' }).click()
  await page.getByLabel('名称').fill(name)
  await page.getByLabel('密钥本体').fill(secret)
  await page.getByRole('button', { name: '保存' }).click()
  await page.getByTestId('stepup-password').fill(PASSWORD)
  await page.getByTestId('stepup-submit').click()
  await expect(page.getByText(name).first()).toBeVisible()
}

test.describe('dashboard real data aggregation', () => {
  test('shows hero, mini cards, upcoming rows, trend and completes a today todo', async ({ page }) => {
    const { csrf } = await registerUser(page.request, 'dash')
    await apiCreate(page.request, csrf, '/subscriptions', {
      service_name: 'Netflix',
      plan: '标准',
      amount: '98',
      currency: 'CNY',
      billing_cycle: 'monthly',
      next_renewal_date: dateAfter(3),
    })
    await apiCreate(page.request, csrf, '/subscriptions', {
      service_name: 'USD Tool',
      amount: '10',
      currency: 'USD',
      billing_cycle: 'monthly',
      next_renewal_date: dateAfter(20),
    })
    await apiCreate(page.request, csrf, '/todos', {
      title: '提交周报',
      due_at: new Date().toISOString(),
      priority: 2,
    })
    await apiCreate(page.request, csrf, '/insurance-policies', {
      name: '医疗险',
      insurer: '测试保险',
      expires_on: dateAfter(10),
    })
    await createVaultItemViaUi(page, 'E2E Key', 'PMS_DASHBOARD_CANARY_SECRET')

    const errors: string[] = []
    page.on('console', (msg) => {
      if (msg.type() === 'error') errors.push(msg.text())
    })
    await page.goto('/')
    await expect(page.getByTestId('hero-value')).toHaveText('¥98')
    await expect(page.getByTestId('hero-card')).toContainText('/ 1 项生效')
    await expect(page.getByTestId('hero-card')).toContainText('另有 1 项非 CNY 订阅未计入')
    await expect(page.getByTestId('hero-card')).toContainText('1 项 7 天内到期')

    const miniValues = page.locator('.mini-card__value')
    await expect(miniValues.nth(0)).toHaveText('1')
    await expect(miniValues.nth(1)).toHaveText('1')
    await expect(miniValues.nth(2)).toHaveText('1')
    await expect(miniValues.nth(3)).toHaveText('1')

    const upcoming = page.locator('.upcoming-row', { hasText: 'Netflix' }).first()
    await expect(upcoming).toContainText('Netflix')
    await expect(upcoming).toContainText('每月')
    await expect(upcoming).toContainText('CNY 98')

    const bars = page.locator('.trend-bar')
    await expect(bars).toHaveCount(6)
    await expect(bars.nth(5)).toHaveClass(/trend-bar--current/)
    await expect(bars.nth(5)).toHaveAttribute('aria-label', /12月|1月|2月|3月|4月|5月|6月|7月|8月|9月|10月|11月/)

    const check = page.locator('[aria-label="完成待办：提交周报"]')
    await expect(check).toBeVisible()
    await check.click()
    await expect(page.locator('[aria-label="完成待办：提交周报"]')).toHaveCount(0)
    await page.reload()
    await expect(page.locator('[aria-label="完成待办：提交周报"]')).toHaveCount(0)
    expect(errors.join('\n')).not.toMatch(/Content Security Policy|Uncaught/i)
  })

  test('shows empty states for a brand-new account', async ({ page }) => {
    await registerUser(page.request, 'dash-empty')
    await page.goto('/')
    await expect(page.getByTestId('hero-value')).toHaveText('¥0')
    await expect(page.getByText('暂无订阅支出')).toBeVisible()
    await expect(page.getByText('暂无即将到期事项')).toBeVisible()
    await expect(page.getByText('今日没有待办')).toBeVisible()
    await expect(page.getByText('暂无提醒记录')).toBeVisible()
  })

  test('isolates main dashboard failures and secondary failures', async ({ page }) => {
    const { csrf } = await registerUser(page.request, 'dash-errors')
    await apiCreate(page.request, csrf, '/todos', {
      title: '仍然可见的待办',
      due_at: new Date().toISOString(),
    })

    await page.route('**/api/v1/dashboard**', (route) => route.abort())
    await page.goto('/')
    await expect(page.locator('.error-card')).toBeVisible()
    await page.unroute('**/api/v1/dashboard**')
    await page.locator('.error-card button').click()
    await expect(page.getByTestId('hero-value')).toHaveText('¥0')

    await page.route('**/api/v1/subscriptions**', (route) => route.abort())
    await page.reload()
    await expect(page.locator('.section-error').first()).toBeVisible()
    await expect(page.getByText('今日待办').first()).toBeVisible()
    await page.unroute('**/api/v1/subscriptions**')

    await page.route('**/api/v1/reminders**', (route) => route.abort())
    await page.reload()
    await expect(page.locator('.section-error').first()).toBeVisible()
    await expect(page.getByTestId('hero-value')).toBeVisible()
  })

  test('export button downloads a JSON file', async ({ page }) => {
    await registerUser(page.request, 'dash-export')
    await page.goto('/')
    await expect(page.getByTestId('hero-value')).toBeVisible()
    const downloadPromise = page.waitForEvent('download')
    await page.getByRole('button', { name: '导出数据' }).click()
    const download = await downloadPromise
    expect(download.suggestedFilename()).toMatch(/\.json$/i)
  })
})
