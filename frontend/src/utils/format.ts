export const CATEGORY_LABELS: Record<string, string> = {
  top: '上装',
  bottom: '下装',
  outerwear: '外套',
  shoes: '鞋履',
  underwear: '内衣',
  accessory: '配饰',
  other: '其他',
}

export const FIT_LABELS: Record<string, string> = {
  tight: '偏紧',
  slightly_tight: '略紧',
  true_to_size: '正合身',
  slightly_loose: '略松',
  loose: '宽松',
}

export const ITEM_TYPE_LABELS: Record<string, string> = {
  api_key: 'API Key',
  password: '账号密码',
  ssh_key: 'SSH 私钥',
  recovery_codes: '恢复码',
  other: '其他',
}

export const CYCLE_LABELS: Record<string, string> = {
  weekly: '每周',
  monthly: '每月',
  quarterly: '每季度',
  yearly: '每年',
  custom: '自定义天数',
}

export const SUBSCRIPTION_STATUS_LABELS: Record<string, string> = {
  active: '生效中',
  paused: '已暂停',
  cancelled: '已取消',
}

export const WISHLIST_STATUS_LABELS: Record<string, string> = {
  wanted: '想要',
  ordered: '已下单',
  acquired: '已获得',
  dropped: '已放弃',
}

export const ASSET_STATUS_LABELS: Record<string, string> = {
  in_use: '使用中',
  stored: '存放中',
  sold: '已出售',
  retired: '已退役',
}

export const DOC_TYPE_LABELS: Record<string, string> = {
  passport: '护照',
  id_card: '身份证',
  driver_license: '驾驶证',
  other: '其他',
}

export const TODO_STATUS_LABELS: Record<string, string> = {
  open: '待办',
  done: '已完成',
  cancelled: '已取消',
}

export const CHANNEL_LABELS: Record<string, string> = {
  in_app: '站内',
  email: '邮件',
  feishu: '飞书',
  webhook: 'Webhook',
}

export const REMINDER_STATUS_LABELS: Record<string, string> = {
  pending: '待发送',
  sending: '发送中',
  sent: '已发送',
  failed: '失败',
  cancelled: '已取消',
}

export const ENTITY_TYPE_LABELS: Record<string, string> = {
  brand: '品牌',
  purchase: '购买',
  wishlist: '愿望单',
  subscription: '订阅',
  asset: '设备',
  document: '证件',
  insurance: '保险',
  vault_item: '保险库',
  todo: '待办',
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return '-'
  const d = new Date(value)
  if (Number.isNaN(d.getTime())) return value
  return d.toLocaleDateString('zh-CN')
}

export function formatDateTime(value: string | null | undefined): string {
  if (!value) return '-'
  const d = new Date(value)
  if (Number.isNaN(d.getTime())) return value
  return d.toLocaleString('zh-CN')
}

export function formatMoney(price: string | null | undefined, currency = 'CNY'): string {
  if (price === null || price === undefined || price === '') return '-'
  return `${currency} ${price}`
}

export function daysLabel(days: number): string {
  if (days < 0) return `已逾期 ${Math.abs(days)} 天`
  if (days === 0) return '今天'
  return `还有 ${days} 天`
}

export function parseRemindDays(value: string): number[] {
  const out: number[] = []
  for (const part of value.split(/[,，\s]+/)) {
    if (!part.trim()) continue
    const n = Number(part)
    if (!Number.isInteger(n) || n < 0 || n > 365) {
      throw new Error('提前天数须为 0-365 的整数')
    }
    if (!out.includes(n)) out.push(n)
  }
  if (out.length > 5) throw new Error('最多 5 个提前天数')
  return out.sort((a, b) => b - a)
}

export function safeNextPath(next: unknown, fallback = '/'): string {
  if (typeof next !== 'string') return fallback
  if (!next.startsWith('/') || next.startsWith('//') || next.includes('://')) return fallback
  if (next.includes('\\')) return fallback
  for (let i = 0; i < next.length; i++) {
    const code = next.charCodeAt(i)
    if (code < 0x20 || code === 0x7f) return fallback
  }
  if (next.startsWith('/login')) return fallback
  return next
}

export function isHttpUrl(value: string | null | undefined): boolean {
  if (!value) return false
  try {
    const url = new URL(value)
    return url.protocol === 'http:' || url.protocol === 'https:'
  } catch {
    return false
  }
}

export function daysUntilDate(value: string | null | undefined): number | null {
  if (!value) return null
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(value)
  if (!match) return null
  const target = new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]))
  if (Number.isNaN(target.getTime())) return null
  const today = new Date()
  const start = new Date(today.getFullYear(), today.getMonth(), today.getDate())
  return Math.round((target.getTime() - start.getTime()) / 86400000)
}

export function dueTone(days: number | null): 'ok' | 'warn' | 'danger' | 'neutral' {
  if (days === null) return 'neutral'
  if (days < 0) return 'danger'
  if (days <= 7) return 'warn'
  return 'ok'
}

export function dueText(days: number | null): string {
  if (days === null) return '未设置'
  if (days < 0) return `已逾期 ${Math.abs(days)} 天`
  if (days === 0) return '今天'
  return `${days} 天后`
}
