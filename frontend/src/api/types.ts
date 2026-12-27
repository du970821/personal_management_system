export interface PageResult<T> {
  items: T[]
  total: number
  page: number
  page_size: number
  total_pages: number
}

export interface UserPublic {
  id: string
  email: string
  timezone: string
  totp_enabled: boolean
  created_at: string
}

export interface AuthSession {
  user: UserPublic
  csrf_token: string
  session: {
    expires_at: string
    idle_expires_in_seconds: number
    step_up_until: string | null
  }
}

export type LoginResponse =
  | { mfa_required: true; expires_in: number }
  | ({ mfa_required: false } & AuthSession)

export interface RegisterResponse {
  user: UserPublic
}

export interface ChangePasswordResponse {
  changed: boolean
  revoked_other_sessions: number
}

export interface StepUpResponse {
  step_up_until: string
}

export interface Tag {
  id: string
  name: string
  color: string
  created_at: string
  updated_at: string
}

export interface BaseEntity {
  id: string
  tags: Tag[]
  is_favorite: boolean
  created_at: string
  updated_at: string
}

export interface BrandStore {
  id: string
  label: string
  url: string
  sort_order: number
}

export interface SizeProfile {
  category: string
  size_label: string
  fit: string | null
  note: string | null
  updated_at: string
}

export interface Brand extends BaseEntity {
  name: string
  notes: string | null
  price_min: string | null
  price_max: string | null
  currency: string
  stores: BrandStore[]
  size_profiles: SizeProfile[]
}

export interface Purchase extends BaseEntity {
  brand_id: string
  brand_name: string
  item_name: string
  category: string
  size_label: string
  price: string | null
  currency: string
  purchased_at: string
  source_url: string | null
  fit_rating: number | null
  fit_note: string | null
  note: string | null
}

export interface WishlistItem extends BaseEntity {
  brand_id: string | null
  brand_name: string | null
  name: string
  category: string
  size_label: string | null
  target_price: string | null
  currency: string
  url: string | null
  priority: number
  status: string
  note: string | null
}

export interface Renewal {
  id: string
  subscription_id: string
  previous_renewal_date: string
  next_renewal_date: string
  renewed_at: string
  amount: string | null
  note: string | null
  created_at: string
}

export interface Subscription extends BaseEntity {
  service_name: string
  plan: string | null
  amount: string
  currency: string
  billing_cycle: string
  cycle_days: number | null
  next_renewal_date: string
  auto_renew: boolean
  cancel_url: string | null
  account_label: string | null
  status: string
  note: string | null
  reminders_enabled: boolean
  remind_days: number[]
  days_until_renewal: number
  renewals?: Renewal[]
}

export interface Asset extends BaseEntity {
  name: string
  category: string | null
  manufacturer: string | null
  model: string | null
  purchase_date: string | null
  purchase_price: string | null
  currency: string
  warranty_expires_on: string | null
  warranty_provider: string | null
  location: string | null
  status: string
  note: string | null
  reminders_enabled: boolean
  remind_days: number[]
}

export interface DocumentItem extends BaseEntity {
  name: string
  doc_type: string
  expires_on: string | null
  location: string | null
  note: string | null
  reminders_enabled: boolean
  remind_days: number[]
}

export interface InsurancePolicy extends BaseEntity {
  name: string
  insurer: string | null
  coverage_type: string | null
  expires_on: string | null
  location: string | null
  note: string | null
  reminders_enabled: boolean
  remind_days: number[]
  premium: string | null
  currency: string
}

export interface VaultItemPublic extends BaseEntity {
  name: string
  item_type: string
  account_label: string | null
  url: string | null
  has_note: boolean
  key_version: number
  last_revealed_at: string | null
}

export interface VaultReveal {
  id: string
  secret: string
  note: string | null
  revealed_at: string
  auto_hide_seconds: number
}

export interface Todo extends BaseEntity {
  title: string
  note: string | null
  due_at: string | null
  remind_at: string | null
  priority: number
  status: string
  completed_at: string | null
}

export interface FavoriteItem {
  entity_type: string
  entity_id: string
  title: string
  subtitle: string
  link: string
  created_at: string
}

export interface SearchResult {
  entity_type: string
  entity_id: string
  title: string
  subtitle: string
  tags: Tag[]
  is_favorite: boolean
  link: string
  updated_at: string
}

export interface NotificationItem {
  id: string
  type: string
  title: string
  body: string
  link: string | null
  read_at: string | null
  created_at: string
}

export interface ReminderJob {
  id: string
  source_type: string
  source_id: string | null
  title: string
  body: string
  link: string | null
  channel: string
  scheduled_at: string
  status: string
  attempts: number
  max_attempts: number
  next_attempt_at: string
  sent_at: string | null
  last_error: string | null
  created_at: string
}

export interface Settings {
  timezone: string
  notification_email: string | null
  email_enabled: boolean
  feishu_enabled: boolean
  webhook_enabled: boolean
  default_remind_days: number[]
  channels: {
    smtp: { configured: boolean }
    feishu: { configured: boolean }
    webhook: { configured: boolean }
  }
  vault: { key_version: number; available_versions: number[]; item_count: number }
  app: { version: string; public_url: string }
}

export interface Dashboard {
  counts: Record<string, number>
  upcoming: Array<{
    type: string
    id: string
    title: string
    date: string
    days_until: number
    link: string
  }>
  recent: Array<{ type: string; id: string; title: string; date: string; link: string }>
}
