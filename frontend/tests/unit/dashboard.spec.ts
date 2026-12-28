import { describe, expect, it } from 'vitest'
import type { Dashboard, ReminderJob, Subscription } from '@/api/types'
import {
  buildMonthlyTrend,
  buildReminderRows,
  buildSummaryText,
  buildTodayTodos,
  buildUpcomingRows,
  computeBadges,
  formatBadgeCount,
  formatCny,
  formatDateSummary,
  greetingFor,
  monthlyAmount,
  nearestInsuranceLabel,
  reminderStatusMeta,
  summarizeSubscriptions,
  upcomingPill,
} from '@/utils/dashboard'

function sub(overrides: Partial<Subscription> = {}): Subscription {
  return {
    id: 's1',
    service_name: 'Test',
    plan: null,
    amount: '30',
    currency: 'CNY',
    billing_cycle: 'monthly',
    cycle_days: null,
    next_renewal_date: '2026-12-20',
    auto_renew: false,
    cancel_url: null,
    account_label: null,
    status: 'active',
    note: null,
    reminders_enabled: true,
    remind_days: [7],
    days_until_renewal: 5,
    tags: [],
    is_favorite: false,
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
    ...overrides,
  }
}

function job(overrides: Partial<ReminderJob> = {}): ReminderJob {
  return {
    id: 'r1',
    source_type: 'subscription',
    source_id: 's1',
    title: '续费提醒',
    body: 'body',
    link: null,
    channel: 'in_app',
    scheduled_at: '2026-12-15T10:00:00Z',
    status: 'sent',
    attempts: 1,
    max_attempts: 3,
    next_attempt_at: '2026-12-15T10:00:00Z',
    sent_at: '2026-12-15T10:01:00Z',
    last_error: null,
    created_at: '2026-12-15T09:00:00Z',
    ...overrides,
  }
}

describe('monthly amount and summary', () => {
  it('computes monthly amounts for every billing cycle and guards invalid values', () => {
    expect(monthlyAmount(sub({ billing_cycle: 'weekly', amount: '12' }))).toBeCloseTo((12 * 52) / 12, 5)
    expect(monthlyAmount(sub({ billing_cycle: 'monthly', amount: '30' }))).toBe(30)
    expect(monthlyAmount(sub({ billing_cycle: 'quarterly', amount: '90' }))).toBe(30)
    expect(monthlyAmount(sub({ billing_cycle: 'yearly', amount: '120' }))).toBe(10)
    expect(monthlyAmount(sub({ billing_cycle: 'custom', amount: '30', cycle_days: 30 }))).toBeCloseTo(
      (30 * (365.25 / 12)) / 30,
      5,
    )
    expect(monthlyAmount(sub({ billing_cycle: 'custom', amount: '30', cycle_days: 0 }))).toBe(0)
    expect(monthlyAmount(sub({ billing_cycle: 'unknown', amount: '30' }))).toBe(0)
    expect(monthlyAmount(sub({ billing_cycle: 'monthly', amount: 'not-a-number' }))).toBe(0)
    expect(monthlyAmount(sub({ billing_cycle: 'monthly', amount: '30', status: 'paused' }))).toBe(0)
  })

  it('sums only active CNY subscriptions and counts non-CNY separately', () => {
    const result = summarizeSubscriptions([
      sub({ id: 'a', amount: '30' }),
      sub({ id: 'b', amount: '90', billing_cycle: 'quarterly' }),
      sub({ id: 'c', amount: '10', currency: 'USD' }),
      sub({ id: 'd', amount: '20', status: 'paused' }),
    ])
    expect(result.monthlyTotal).toBeCloseTo(60, 5)
    expect(result.includedCount).toBe(2)
    expect(result.nonCnyCount).toBe(1)
    expect(result.byId.size).toBe(3)
  })

  it('handles empty lists and selects the nearest due subscription', () => {
    const empty = summarizeSubscriptions([])
    expect(empty.monthlyTotal).toBe(0)
    expect(empty.includedCount).toBe(0)
    expect(empty.due7).toBe(0)
    expect(empty.nearest).toBeNull()

    const near = summarizeSubscriptions([
      sub({ id: 'far', next_renewal_date: '2026-12-22', days_until_renewal: 7 }),
      sub({ id: 'near', next_renewal_date: '2026-12-16', days_until_renewal: 1 }),
      sub({ id: 'late', next_renewal_date: '2026-12-10', days_until_renewal: -5 }),
      sub({ id: 'later', next_renewal_date: '2026-12-24', days_until_renewal: 8 }),
    ])
    expect(near.due7).toBe(2)
    expect(near.nearest?.id).toBe('near')
  })

  it('formats CNY values without trailing zeros', () => {
    expect(formatCny(0)).toBe('¥0')
    expect(formatCny(486)).toBe('¥486')
    expect(formatCny(486.5)).toBe('¥486.5')
    expect(formatCny(486.456)).toBe('¥486.46')
    expect(formatCny(Number.NaN)).toBe('¥0')
  })
})

describe('monthly trend', () => {
  const now = new Date(2026, 11, 15, 12, 0, 0)

  it('builds 6 local months ending with the current month', () => {
    const points = buildMonthlyTrend([sub({ created_at: '2026-01-01T00:00:00Z', amount: '30' })], now)
    expect(points).toHaveLength(6)
    expect(points.map((p) => p.key)).toEqual(['2026-07', '2026-08', '2026-09', '2026-10', '2026-11', '2026-12'])
    expect(points.map((p) => p.label)).toEqual(['7月', '8月', '9月', '10月', '11月', '12月'])
    expect(points[5].isCurrent).toBe(true)
    expect(points.every((p) => p.value === 30)).toBe(true)
  })

  it('respects creation boundaries and keeps current month equal to hero total', () => {
    const createdJulyEnd = sub({
      id: 'july',
      amount: '10',
      created_at: new Date(2026, 6, 31, 23, 59, 59).toISOString(),
    })
    const createdAugustStart = sub({
      id: 'aug',
      amount: '20',
      created_at: new Date(2026, 7, 1, 0, 0, 0).toISOString(),
    })
    const invalidDate = sub({
      id: 'invalid',
      amount: '5',
      created_at: 'not-a-date',
    })
    const future = sub({
      id: 'future',
      amount: '7',
      created_at: new Date(2027, 5, 1).toISOString(),
    })
    const points = buildMonthlyTrend([createdJulyEnd, createdAugustStart, invalidDate, future], now)
    expect(points[0].key).toBe('2026-07')
    expect(points[0].value).toBeCloseTo(15, 5)
    expect(points[1].value).toBeCloseTo(35, 5)
    expect(points[5].value).toBeCloseTo(42, 5)
    expect(points[5].value).toBeCloseTo(summarizeSubscriptions([createdJulyEnd, createdAugustStart, invalidDate, future]).monthlyTotal, 5)
  })

  it('returns all zero values when there are no active CNY subscriptions', () => {
    const points = buildMonthlyTrend([sub({ currency: 'USD' })], now)
    expect(points.every((p) => p.value === 0)).toBe(true)
  })
})

describe('today todos and upcoming rows', () => {
  const upcoming: Dashboard['upcoming'] = [
    { type: 'todo', id: 't1', title: '待办：提交周报', date: '2026-12-15', days_until: 0, link: '/todos' },
    { type: 'todo', id: 't2', title: '待办：逾期任务', date: '2026-12-13', days_until: -2, link: '/todos' },
    { type: 'todo', id: 't3', title: '待办：明天', date: '2026-12-16', days_until: 1, link: '/todos' },
    { type: 'subscription', id: 's1', title: '订阅：Netflix', date: '2026-12-16', days_until: 1, link: '/subscriptions' },
    { type: 'subscription', id: 'sX', title: '订阅：Unknown', date: '2026-12-20', days_until: 5, link: '/subscriptions' },
    { type: 'document', id: 'd1', title: '证件：护照', date: '2026-12-15', days_until: 0, link: '/documents' },
  ]

  it('keeps only today/overdue todos and strips the todo prefix', () => {
    const result = buildTodayTodos(upcoming)
    expect(result.todayCount).toBe(1)
    expect(result.overdueCount).toBe(1)
    expect(result.items.map((item) => item.id)).toEqual(['t2', 't1'])
    expect(result.items[1].title).toBe('提交周报')
    expect(result.items[0].overdueLabel).toBe('已逾期 2 天')
    expect(result.items[1].overdueLabel).toBe('今天')
  })

  it('maps upcoming pills for overdue, today, 1-7, 8-30 and >30', () => {
    expect(upcomingPill(-3)).toEqual({ label: '已逾期 3 天', tone: 'danger' })
    expect(upcomingPill(0)).toEqual({ label: '今天', tone: 'warn' })
    expect(upcomingPill(7)).toEqual({ label: '7 天后', tone: 'warn' })
    expect(upcomingPill(8)).toEqual({ label: '8 天后', tone: 'ok' })
    expect(upcomingPill(31).tone).toBe('neutral')
  })

  it('joins subscription details and degrades gracefully when missing', () => {
    const subs = new Map([['s1', sub({ id: 's1', service_name: 'Netflix', plan: '标准', amount: '98', billing_cycle: 'monthly', next_renewal_date: '2026-12-16' })]])
    const rows = buildUpcomingRows(upcoming, subs)
    const netflix = rows.find((r) => r.id === 's1')!
    expect(netflix.title).toBe('Netflix')
    expect(netflix.plan).toBe('标准')
    expect(netflix.subtitle).toBe('每月 · 12-16 到期')
    expect(netflix.amountText).toBe('CNY 98')
    expect(netflix.cycleLabel).toBe('每月')
    expect(netflix.monogram).toBe('N')

    const missing = rows.find((r) => r.id === 'sX')!
    expect(missing.title).toBe('Unknown')
    expect(missing.amountText).toBeNull()
    expect(missing.subtitle).toContain('订阅')

    const doc = rows.find((r) => r.id === 'd1')!
    expect(doc.title).toBe('护照')
    expect(doc.subtitle).toBe('证件 · 12-15')
  })
})

describe('reminder rows and badges', () => {
  const now = new Date('2026-12-15T10:05:00Z')

  it('maps statuses with labels and tones distinct from failures', () => {
    expect(reminderStatusMeta('sent', 1)).toEqual({ label: '成功', tone: 'ok' })
    expect(reminderStatusMeta('pending', 0)).toEqual({ label: '待发送', tone: 'info' })
    expect(reminderStatusMeta('pending', 1)).toEqual({ label: '重试', tone: 'warn' })
    expect(reminderStatusMeta('sending', 0)).toEqual({ label: '发送中', tone: 'info' })
    expect(reminderStatusMeta('failed', 3)).toEqual({ label: '失败', tone: 'danger' })
    expect(reminderStatusMeta('cancelled', 0)).toEqual({ label: '已取消', tone: 'neutral' })
  })

  it('builds subtitles for sent, retry and failed jobs', () => {
    const rows = buildReminderRows(
      [
        job({ id: 'sent', status: 'sent', sent_at: '2026-12-15T10:02:00Z' }),
        job({
          id: 'retry',
          status: 'pending',
          attempts: 2,
          next_attempt_at: '2026-12-15T10:15:00Z',
        }),
        job({ id: 'fail', status: 'failed', attempts: 3 }),
      ],
      now,
    )
    expect(rows[0].statusLabel).toBe('成功')
    expect(rows[0].subtitle).toMatch(/\d{2}:\d{2}/)
    expect(rows[1].statusLabel).toBe('重试')
    expect(rows[1].subtitle).toContain('第 2/3 次')
    expect(rows[1].subtitle).toContain('10 分钟后重试')
    expect(rows[2].statusLabel).toBe('失败')
    expect(rows[2].subtitle).toContain('第 3/3 次')
  })

  it('computes sidebar badges and caps display at 99+', () => {
    const data: Dashboard = {
      counts: { open_todos: 120, vault_items: 2 },
      upcoming: [
        { type: 'subscription', id: '1', title: 'a', date: '2026-12-15', days_until: 0, link: '/' },
        { type: 'subscription', id: '2', title: 'b', date: '2026-12-25', days_until: 7, link: '/' },
        { type: 'subscription', id: '3', title: 'c', date: '2026-12-26', days_until: 8, link: '/' },
        { type: 'subscription', id: '4', title: 'd', date: '2026-12-10', days_until: -5, link: '/' },
        { type: 'document', id: '5', title: 'e', date: '2026-12-15', days_until: 0, link: '/' },
      ],
      recent: [],
    }
    expect(computeBadges(data)).toEqual({ subscriptions: 2, documents: 1, todos: 120 })
    expect(computeBadges(null)).toEqual({ subscriptions: 0, documents: 0, todos: 0 })
    expect(formatBadgeCount(0)).toBeNull()
    expect(formatBadgeCount(7)).toBe('7')
    expect(formatBadgeCount(99)).toBe('99')
    expect(formatBadgeCount(100)).toBe('99+')
  })

  it('formats greeting, date summary and insurance hint', () => {
    expect(greetingFor(8, 'alice@example.invalid')).toBe('早上好，alice 👋')
    expect(greetingFor(14, 'bob@example.invalid')).toBe('下午好，bob 👋')
    expect(greetingFor(20, '')).toBe('晚上好，你 👋')
    expect(formatDateSummary(new Date(2026, 11, 15))).toBe('12 月 15 日 周二')
    expect(buildSummaryText(2, 3)).toBe('有 2 项订阅即将到期，3 个待办今天截止')
    const upcoming = [
      { type: 'insurance', id: 'i1', title: '保单', date: '2026-12-20', days_until: 5, link: '/' },
      { type: 'insurance', id: 'i2', title: '保单2', date: '2026-12-16', days_until: 1, link: '/' },
    ]
    expect(nearestInsuranceLabel(upcoming)).toBe('最近到期 2026-12')
    expect(nearestInsuranceLabel([])).toBe('30 天内无到期')
  })
})
