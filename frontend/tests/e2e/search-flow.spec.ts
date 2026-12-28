import { expect, test } from '@playwright/test'
import crypto from 'node:crypto'

const PASSWORD = 'E2E-Strong-Pass-2026!'

function uniqueEmail(): string {
  return `e2e-search-${Date.now()}-${crypto.randomBytes(4).toString('hex')}@example.invalid`
}

function dateAfter(days: number): string {
  return new Date(Date.now() + days * 86400000).toISOString().slice(0, 10)
}

test.describe('global search on /search', () => {
  test('topbar input updates the query and results live while already on /search', async ({ page }) => {
    const email = uniqueEmail()
    const res = await page.request.post('/api/v1/auth/register', { data: { email, password: PASSWORD } })
    expect(res.status()).toBe(201)
    const { csrf_token: csrf } = await res.json()

    for (const serviceName of ['Netflix', '护照续签']) {
      const created = await page.request.post('/api/v1/subscriptions', {
        data: {
          service_name: serviceName,
          amount: '10',
          currency: 'CNY',
          billing_cycle: 'monthly',
          next_renewal_date: dateAfter(20),
        },
        headers: { 'X-CSRF-Token': csrf },
      })
      expect(created.status()).toBeLessThan(300)
    }

    await page.goto('/search?q=Netflix')
    await expect(page.locator('.result-title')).toContainText('Netflix')

    const input = page.locator('.topbar-search input')
    await input.fill('护照')
    await expect.poll(() => new URL(page.url()).searchParams.get('q')).toBe('护照')
    await expect(page.locator('.result-title')).toContainText('护照续签')
    await expect(page.locator('.result-title')).not.toContainText('Netflix')

    await input.fill('')
    await expect.poll(() => new URL(page.url()).searchParams.get('q')).toBeNull()
    await expect(page.getByText('请输入关键词开始搜索')).toBeVisible()
  })
})
