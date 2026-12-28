import type { Dashboard, ReminderJob, Subscription } from '@/api/types'
import { CYCLE_LABELS, formatMoney } from '@/utils/format'

export interface MonthlyPoint {
  key: string
  label: string
  value: number
  isCurrent: boolean
}

export interface SubscriptionSummary {
  monthlyTotal: number
  includedCount: number
  nonCnyCount: number
  due7: number
  nearest: Subscription | null
  byId: Map<string, Subscription>
}

export interface UpcomingRow {
  key: string
  type: string
  id: string
  title: string
  plan: string | null
  subtitle: string
  date: string
  daysUntil: number
  link: string
  monogram: string
  pillLabel: string
  pillTone: 'ok' | 'warn' | 'danger' | 'neutral'
  cycleLabel: string | null
  amountText: string | null
}

export interface TodayTodoItem {
  id: string
  title: string
  date: string
  daysUntil: number
  overdueLabel: string
}

export interface TodayTodos {
  items: TodayTodoItem[]
  todayCount: number
  overdueCount: number
}

export type PillTone = 'ok' | 'warn' | 'danger' | 'info' | 'neutral'

export interface ReminderRow {
  id: string
  title: string
  subtitle: string
  channel: string
  status: string
  statusLabel: string
  statusTone: PillTone
}

export interface BadgeCounts {
  subscriptions: number
  documents: number
  todos: number
}

export const UPCOMING_TYPE_LABELS: Record<string, string> = {
  subscription: '订阅',
  asset: '设备保修',
  document: '证件',
  insurance: '保险',
  todo: '待办',
}

export const REMINDER_STATUS_META: Record<string, { label: string; tone: PillTone }> = {
  sent: { label: '成功', tone: 'ok' },
  pending: { label: '待发送', tone: 'info' },
  sending: { label: '发送中', tone: 'info' },
  failed: { label: '失败', tone: 'danger' },
  cancelled: { label: '已取消', tone: 'neutral' },
}

function round2(value: number): number {
  return Math.round(value * 100) / 100
}

export function isCny(sub: Pick<Subscription, 'currency'>): boolean {
  return sub.currency === 'CNY'
}

export function monthlyAmount(sub: Subscription): number {
  if (sub.status && sub.status !== 'active') return 0
  const amount = Number(sub.amount)
  if (!Number.isFinite(amount)) return 0
  switch (sub.billing_cycle) {
    case 'weekly':
      return (amount * 52) / 12
    case 'monthly':
      return amount
    case 'quarterly':
      return amount / 3
    case 'yearly':
      return amount / 12
    case 'custom': {
      const days = Number(sub.cycle_days)
      if (!Number.isFinite(days) || days <= 0) return 0
      return (amount * (365.25 / 12)) / days
    }
    default:
      return 0
  }
}

export function formatCny(amount: number): string {
  if (!Number.isFinite(amount)) return '¥0'
  const rounded = round2(amount)
  const negative = rounded < 0
  const absolute = Math.abs(rounded)
  const text = Number.isInteger(absolute) ? String(absolute) : String(absolute).replace(/0+$/, '').replace(/\.$/, '')
  return `${negative ? '-' : ''}¥${text}`
}

export function summarizeSubscriptions(subs: Subscription[]): SubscriptionSummary {
  const active = subs.filter((sub) => sub.status === 'active')
  const byId = new Map<string, Subscription>()
  for (const sub of active) byId.set(sub.id, sub)

  let monthlyTotal = 0
  let includedCount = 0
  let nonCnyCount = 0
  for (const sub of active) {
    if (!isCny(sub)) {
      nonCnyCount += 1
      continue
    }
    monthlyTotal += monthlyAmount(sub)
    includedCount += 1
  }

  const due = active.filter((sub) => sub.days_until_renewal >= 0 && sub.days_until_renewal <= 7)
  let nearest: Subscription | null = null
  for (const sub of due) {
    if (!nearest || sub.next_renewal_date < nearest.next_renewal_date) nearest = sub
  }

  return {
    monthlyTotal: round2(monthlyTotal),
    includedCount,
    nonCnyCount,
    due7: due.length,
    nearest,
    byId,
  }
}

function monthKey(year: number, monthIndex: number): string {
  return `${year}-${String(monthIndex + 1).padStart(2, '0')}`
}

export function buildMonthlyTrend(subs: Subscription[], now: Date = new Date()): MonthlyPoint[] {
  const activeCny = subs.filter((sub) => sub.status === 'active' && isCny(sub))
  const points: MonthlyPoint[] = []
  for (let offset = 5; offset >= 0; offset--) {
    const base = new Date(now.getFullYear(), now.getMonth() - offset, 1)
    const year = base.getFullYear()
    const month = base.getMonth()
    const endOfMonth = new Date(year, month + 1, 0, 23, 59, 59, 999).getTime()
    const isCurrent = offset === 0
    let total = 0
    for (const sub of activeCny) {
      const created = new Date(sub.created_at).getTime()
      if (isCurrent) {
        total += monthlyAmount(sub)
      } else if (Number.isNaN(created) || created <= endOfMonth) {
        total += monthlyAmount(sub)
      }
    }
    points.push({
      key: monthKey(year, month),
      label: `${month + 1}月`,
      value: round2(total),
      isCurrent,
    })
  }
  return points
}

function stripPrefix(title: string): string {
  return String(title || '').replace(/^[^：:]{1,12}[：:]\s*/, '').trim()
}

function monogramOf(name: string): string {
  const text = String(name || '').trim()
  if (!text) return '?'
  const first = Array.from(text)[0] || '?'
  return first.toUpperCase()
}

export function upcomingPill(daysUntil: number): { label: string; tone: 'ok' | 'warn' | 'danger' | 'neutral' } {
  if (daysUntil < 0) return { label: `已逾期 ${Math.abs(daysUntil)} 天`, tone: 'danger' }
  if (daysUntil === 0) return { label: '今天', tone: 'warn' }
  if (daysUntil <= 7) return { label: `${daysUntil} 天后`, tone: 'warn' }
  if (daysUntil <= 30) return { label: `${daysUntil} 天后`, tone: 'ok' }
  return { label: `${daysUntil} 天后`, tone: 'neutral' }
}

function shortDate(value: string): string {
  const match = /^\d{4}-(\d{2})-(\d{2})/.exec(String(value || ''))
  return match ? `${match[1]}-${match[2]}` : String(value || '')
}

export function buildUpcomingRows(
  upcoming: Dashboard['upcoming'],
  subsById: Map<string, Subscription>,
): UpcomingRow[] {
  return (upcoming || []).map((item) => {
    const pill = upcomingPill(item.days_until)
    if (item.type === 'subscription') {
      const sub = subsById.get(item.id)
      if (sub) {
        const cycleLabel = CYCLE_LABELS[sub.billing_cycle] || sub.billing_cycle
        return {
          key: `${item.type}:${item.id}`,
          type: item.type,
          id: item.id,
          title: sub.service_name,
          plan: sub.plan || null,
          subtitle: `${cycleLabel} · ${shortDate(sub.next_renewal_date)} 到期`,
          date: item.date,
          daysUntil: item.days_until,
          link: item.link || '/subscriptions',
          monogram: monogramOf(sub.service_name),
          pillLabel: pill.label,
          pillTone: pill.tone,
          cycleLabel,
          amountText: formatMoney(sub.amount, sub.currency),
        }
      }
      const name = stripPrefix(item.title) || item.title
      return {
        key: `${item.type}:${item.id}`,
        type: item.type,
        id: item.id,
        title: name,
        plan: null,
        subtitle: `订阅 · ${shortDate(item.date)} 到期`,
        date: item.date,
        daysUntil: item.days_until,
        link: item.link || '/subscriptions',
        monogram: monogramOf(name),
        pillLabel: pill.label,
        pillTone: pill.tone,
        cycleLabel: null,
        amountText: null,
      }
    }
    const name = stripPrefix(item.title) || item.title
    const typeLabel = UPCOMING_TYPE_LABELS[item.type] || item.type
    return {
      key: `${item.type}:${item.id}`,
      type: item.type,
      id: item.id,
      title: name,
      plan: null,
      subtitle: `${typeLabel} · ${shortDate(item.date)}`,
      date: item.date,
      daysUntil: item.days_until,
      link: item.link || '/',
      monogram: monogramOf(name),
      pillLabel: pill.label,
      pillTone: pill.tone,
      cycleLabel: null,
      amountText: null,
    }
  })
}

export function buildTodayTodos(upcoming: Dashboard['upcoming']): TodayTodos {
  const todoUpcoming = (upcoming || []).filter((item) => item.type === 'todo')
  const items: TodayTodoItem[] = todoUpcoming
    .filter((item) => item.days_until <= 0)
    .slice()
    .sort((a, b) => a.date.localeCompare(b.date) || a.title.localeCompare(b.title))
    .slice(0, 5)
    .map((item) => ({
      id: item.id,
      title: stripPrefix(item.title) || item.title,
      date: item.date,
      daysUntil: item.days_until,
      overdueLabel: item.days_until === 0 ? '今天' : `已逾期 ${Math.abs(item.days_until)} 天`,
    }))
  const todayCount = todoUpcoming.filter((item) => item.days_until === 0).length
  const overdueCount = todoUpcoming.filter((item) => item.days_until < 0).length
  return { items, todayCount, overdueCount }
}

function clock(value: string | null | undefined): string {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  return `${String(date.getHours()).padStart(2, '0')}:${String(date.getMinutes()).padStart(2, '0')}`
}

export function reminderStatusMeta(status: string, attempts = 0): { label: string; tone: PillTone } {
  if (status === 'pending' && attempts > 0) return { label: '重试', tone: 'warn' }
  return REMINDER_STATUS_META[status] || { label: status || '未知', tone: 'neutral' }
}

export function buildReminderRows(jobs: ReminderJob[], now: Date = new Date()): ReminderRow[] {
  return (jobs || []).map((job) => {
    const meta = reminderStatusMeta(job.status, job.attempts)
    let subtitle = ''
    if (job.status === 'failed' || (job.status === 'pending' && job.attempts > 0)) {
      subtitle = `第 ${job.attempts}/${job.max_attempts} 次`
      if (job.next_attempt_at) {
        const next = new Date(job.next_attempt_at).getTime()
        if (!Number.isNaN(next)) {
          const minutes = Math.max(1, Math.round((next - now.getTime()) / 60000))
          subtitle += ` · ${minutes} 分钟后重试`
        }
      }
    } else if (job.status === 'sent') {
      subtitle = clock(job.sent_at || job.created_at) || '已发送'
    } else {
      const when = job.scheduled_at || job.created_at
      subtitle = clock(when) || '计划发送'
    }
    return {
      id: job.id,
      title: job.title,
      subtitle,
      channel: job.channel,
      status: job.status,
      statusLabel: meta.label,
      statusTone: meta.tone,
    }
  })
}

export function computeBadges(data: Dashboard | null | undefined): BadgeCounts {
  if (!data) return { subscriptions: 0, documents: 0, todos: 0 }
  const upcoming = data.upcoming || []
  return {
    subscriptions: upcoming.filter(
      (item) => item.type === 'subscription' && item.days_until >= 0 && item.days_until <= 7,
    ).length,
    documents: upcoming.filter((item) => item.type === 'document').length,
    todos: data.counts?.open_todos ?? 0,
  }
}

export function formatBadgeCount(count: number): string | null {
  if (!Number.isFinite(count) || count <= 0) return null
  return count > 99 ? '99+' : String(count)
}

export function greetingFor(hour: number, email?: string | null): string {
  const greeting = hour < 12 ? '早上好' : hour < 18 ? '下午好' : '晚上好'
  const name = (email || '').split('@')[0] || '你'
  return `${greeting}，${name} 👋`
}

const WEEKDAYS = ['日', '一', '二', '三', '四', '五', '六']

export function formatDateSummary(now: Date = new Date()): string {
  return `${now.getMonth() + 1} 月 ${now.getDate()} 日 周${WEEKDAYS[now.getDay()]}`
}

export function buildSummaryText(due7: number, todayTodos: number): string {
  return `有 ${due7} 项订阅即将到期，${todayTodos} 个待办今天截止`
}

export function nearestInsuranceLabel(upcoming: Dashboard['upcoming']): string {
  const insurance = (upcoming || []).filter((item) => item.type === 'insurance')
  if (!insurance.length) return '30 天内无到期'
  const nearest = insurance.slice().sort((a, b) => a.date.localeCompare(b.date))[0]
  const match = /^(\d{4})-(\d{2})/.exec(nearest.date)
  return match ? `最近到期 ${match[1]}-${match[2]}` : '30 天内无到期'
}
