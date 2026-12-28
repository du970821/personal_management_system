import { describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { createPinia, setActivePinia } from 'pinia'
import { nextTick } from 'vue'
import { contrastRatio } from '@/utils/color'
import type { Subscription } from '@/api/types'
import { buildMonthlyTrend, type MonthlyPoint, type ReminderRow, type TodayTodoItem, type UpcomingRow } from '@/utils/dashboard'

const routerPush = vi.hoisted(() => vi.fn())
vi.mock('vue-router', () => ({
  useRouter: () => ({ push: routerPush, replace: vi.fn() }),
  useRoute: () => ({ path: '/', query: {} }),
}))

import PageHeader from '@/components/PageHeader.vue'
import PageError from '@/components/PageError.vue'
import EmptyState from '@/components/EmptyState.vue'
import StatusPill from '@/components/StatusPill.vue'
import MonogramBadge from '@/components/MonogramBadge.vue'
import TagChip from '@/components/TagChip.vue'
import ThemeToggle from '@/components/ThemeToggle.vue'
import SectionError from '@/components/SectionError.vue'
import HeroSpendCard from '@/components/dashboard/HeroSpendCard.vue'
import MiniStatCard from '@/components/dashboard/MiniStatCard.vue'
import UpcomingCard from '@/components/dashboard/UpcomingCard.vue'
import TodayTodosCard from '@/components/dashboard/TodayTodosCard.vue'
import SpendTrendCard from '@/components/dashboard/SpendTrendCard.vue'
import RecentRemindersCard from '@/components/dashboard/RecentRemindersCard.vue'
import { useThemeStore } from '@/stores/theme'

function mountWithPlugins(component: any, options: Record<string, unknown> = {}) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const theme = useThemeStore()
  theme.preference = 'light'
  theme.resolved = 'light'
  return mount(component, {
    ...options,
    global: {
      plugins: [pinia, ElementPlus],
      stubs: { teleport: true },
      ...(options.global as Record<string, unknown> | undefined),
    },
  })
}

const sampleSub = (): Subscription => ({
  id: 's1',
  service_name: 'Netflix',
  plan: '标准',
  amount: '98',
  currency: 'CNY',
  billing_cycle: 'monthly',
  cycle_days: null,
  next_renewal_date: '2026-12-16',
  auto_renew: false,
  cancel_url: null,
  account_label: null,
  status: 'active',
  note: null,
  reminders_enabled: true,
  remind_days: [7],
  days_until_renewal: 1,
  tags: [],
  is_favorite: false,
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
})

const trend: MonthlyPoint[] = [
  { key: '2026-07', label: '7月', value: 60, isCurrent: false },
  { key: '2026-08', label: '8月', value: 60, isCurrent: false },
  { key: '2026-09', label: '9月', value: 60, isCurrent: false },
  { key: '2026-10', label: '10月', value: 60, isCurrent: false },
  { key: '2026-11', label: '11月', value: 60, isCurrent: false },
  { key: '2026-12', label: '12月', value: 98, isCurrent: true },
]

describe('shared components', () => {
  it('PageHeader renders h2 by default and h1 when requested', () => {
    const h2 = mountWithPlugins(PageHeader, { props: { title: '订阅与续费', description: '说明' } })
    expect(h2.find('h2.page-title').text()).toBe('订阅与续费')
    expect(h2.find('h1').exists()).toBe(false)
    const h1 = mountWithPlugins(PageHeader, { props: { title: '标题', level: 'h1' } })
    expect(h1.find('h1.page-title').text()).toBe('标题')
  })

  it('StatusPill and MonogramBadge render readable labels/letters', () => {
    const pill = mountWithPlugins(StatusPill, { props: { tone: 'ok', label: '成功' } })
    expect(pill.classes()).toContain('pms-pill--ok')
    expect(pill.text()).toBe('成功')
    const badge = mountWithPlugins(MonogramBadge, { props: { name: 'netflix', type: 'subscription' } })
    expect(badge.text()).toBe('N')
    expect(badge.attributes('aria-hidden')).toBe('true')
    const channel = mountWithPlugins(MonogramBadge, { props: { name: 'email', channel: 'email' } })
    expect(channel.find('svg').exists()).toBe(true)
  })

  it('EmptyState and SectionError expose guidance text and retry', async () => {
    const empty = mountWithPlugins(EmptyState, {
      props: { title: '还没有订阅', description: '添加第一个订阅' },
      slots: { default: '<button class="action">添加第一个订阅</button>' },
    })
    expect(empty.text()).toContain('还没有订阅')
    expect(empty.find('.action').exists()).toBe(true)
    const error = mountWithPlugins(SectionError, { props: { message: '加载失败' } })
    await error.find('button').trigger('click')
    expect(error.emitted('retry')).toHaveLength(1)
  })

  it('PageError shows the message and emits retry', async () => {
    const wrapper = mountWithPlugins(PageError, { props: { message: '请求失败 (请求 ID: req_1)' } })
    expect(wrapper.text()).toContain('请求失败')
    await wrapper.find('button').trigger('click')
    expect(wrapper.emitted('retry')).toHaveLength(1)
  })

  it('TagChip keeps legacy #409EFF data readable and invalid colors fall back', () => {
    const wrapper = mountWithPlugins(TagChip, { props: { name: '旧标签', color: '#409EFF' } })
    const el = wrapper.find('.tag-chip')
    expect(el.attributes('style')).toContain('background-color')
    const style = (el.element as HTMLElement).style
    expect(contrastRatio(style.color, style.backgroundColor)).toBeGreaterThanOrEqual(4.5)
    const fallback = mountWithPlugins(TagChip, { props: { name: '未知', color: 'not-a-color' } })
    expect(fallback.classes()).toContain('tag-chip--default')
  })

  it('ThemeToggle reflects resolved theme under light and dark data-theme', async () => {
    document.documentElement.setAttribute('data-theme', 'light')
    const wrapper = mountWithPlugins(ThemeToggle)
    expect(wrapper.attributes('aria-label')).toBe('切换到深色主题')
    const theme = useThemeStore()
    theme.setPreference('dark')
    await nextTick()
    expect(document.documentElement.getAttribute('data-theme')).toBe('dark')
    expect(wrapper.attributes('aria-label')).toBe('切换到浅色主题')
    expect(wrapper.find('[data-testid="theme-toggle"]').exists()).toBe(true)
    theme.setPreference('light')
  })
})

describe('dashboard components in both themes', () => {
  it('HeroSpendCard renders monthly total, chips and trend sparkline', () => {
    for (const themeName of ['light', 'dark']) {
      document.documentElement.setAttribute('data-theme', themeName)
      const wrapper = mountWithPlugins(HeroSpendCard, {
        props: {
          monthlyTotal: 486,
          includedCount: 4,
          nonCnyCount: 1,
          due7: 2,
          nearest: sampleSub(),
          trend,
        },
      })
      expect(wrapper.find('[data-testid="hero-value"]').text()).toBe('¥486')
      expect(wrapper.text()).toContain('/ 4 项生效')
      expect(wrapper.text()).toContain('2 项 7 天内到期')
      expect(wrapper.text()).toContain('另有 1 项非 CNY 订阅未计入')
      expect(wrapper.find('svg').attributes('aria-label')).toContain('12月¥98')
      expect(document.documentElement.getAttribute('data-theme')).toBe(themeName)
    }
  })

  it('MiniStatCard renders icon, value, unit and hint', () => {
    const wrapper = mountWithPlugins(MiniStatCard, {
      props: { icon: 'lock', label: '保险库条目', value: 3, unit: '条', hint: 'AES-256-GCM 加密' },
    })
    expect(wrapper.text()).toContain('保险库条目')
    expect(wrapper.find('.mini-card__value').text()).toBe('3')
    expect(wrapper.text()).toContain('AES-256-GCM 加密')
  })

  it('UpcomingCard renders rows, pills, empty state and navigates on click', async () => {
    const rows: UpcomingRow[] = [
      {
        key: 'subscription:s1',
        type: 'subscription',
        id: 's1',
        title: 'Netflix',
        plan: '标准',
        subtitle: '每月 · 12-16 到期',
        date: '2026-12-16',
        daysUntil: 1,
        link: '/subscriptions',
        monogram: 'N',
        pillLabel: '1 天后',
        pillTone: 'warn',
        cycleLabel: '每月',
        amountText: 'CNY 98',
      },
    ]
    routerPush.mockReset()
    const wrapper = mountWithPlugins(UpcomingCard, { props: { rows } })
    expect(wrapper.text()).toContain('Netflix')
    expect(wrapper.text()).toContain('1 天后')
    await wrapper.find('.upcoming-row').trigger('click')
    expect(routerPush).toHaveBeenCalledWith('/subscriptions')

    const empty = mountWithPlugins(UpcomingCard, { props: { rows: [] } })
    expect(empty.text()).toContain('暂无即将到期事项')
  })

  it('TodayTodosCard exposes a 40px checkbox and emits complete', async () => {
    const items: TodayTodoItem[] = [
      { id: 't1', title: '提交周报', date: '2026-12-15', daysUntil: 0, overdueLabel: '今天' },
    ]
    const wrapper = mountWithPlugins(TodayTodosCard, { props: { items } })
    const check = wrapper.find('[aria-label="完成待办：提交周报"]')
    expect(check.exists()).toBe(true)
    expect(check.attributes('role')).toBe('checkbox')
    await check.trigger('click')
    expect(wrapper.emitted('complete')?.[0]?.[0]).toEqual(items[0])

    const empty = mountWithPlugins(TodayTodosCard, { props: { items: [] } })
    expect(empty.text()).toContain('今日没有待办')
  })

  it('SpendTrendCard renders 6 bars with accessible labels and current month value', () => {
    const wrapper = mountWithPlugins(SpendTrendCard, { props: { points: trend, hasData: true } })
    const bars = wrapper.findAll('.trend-bar')
    expect(bars).toHaveLength(6)
    expect(bars[5].classes()).toContain('trend-bar--current')
    expect(bars[5].attributes('aria-label')).toBe('12月：¥98')
    expect(wrapper.text()).toContain('按生效订阅月化估算')
    const empty = mountWithPlugins(SpendTrendCard, { props: { points: buildMonthlyTrend([], new Date()), hasData: false } })
    expect(empty.text()).toContain('暂无订阅支出')
  })

  it('RecentRemindersCard maps status pills and shows empty/error states', () => {
    const rows: ReminderRow[] = [
      { id: 'r1', title: '续费提醒', subtitle: '10:00', channel: 'email', status: 'sent', statusLabel: '成功', statusTone: 'ok' },
      { id: 'r2', title: '重试提醒', subtitle: '第 1/3 次', channel: 'feishu', status: 'pending', statusLabel: '重试', statusTone: 'warn' },
    ]
    const wrapper = mountWithPlugins(RecentRemindersCard, { props: { rows } })
    expect(wrapper.text()).toContain('成功')
    expect(wrapper.text()).toContain('重试')
    expect(wrapper.findAll('.pms-pill')).toHaveLength(2)
    const empty = mountWithPlugins(RecentRemindersCard, { props: { rows: [] } })
    expect(empty.text()).toContain('暂无提醒记录')
    const error = mountWithPlugins(RecentRemindersCard, { props: { rows: [], error: '提醒加载失败' } })
    expect(error.text()).toContain('提醒加载失败')
  })
})
