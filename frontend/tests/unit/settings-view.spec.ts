import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { createPinia, setActivePinia } from 'pinia'

const mocks = vi.hoisted(() => ({
  api: vi.fn(),
  downloadFile: vi.fn(),
  routerPush: vi.fn(),
  routerReplace: vi.fn(),
}))

vi.mock('vue-router', () => ({
  useRouter: () => ({ push: mocks.routerPush, replace: mocks.routerReplace }),
}))

vi.mock('@/api/http', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/http')>()
  return {
    ...actual,
    api: mocks.api,
    downloadFile: mocks.downloadFile,
  }
})

import { ApiError } from '@/api/http'
import SettingsView from '@/views/SettingsView.vue'
import { useAuthStore } from '@/stores/auth'

const settingsPayload = {
  timezone: 'Asia/Shanghai',
  notification_email: 'user@example.invalid',
  email_enabled: false,
  feishu_enabled: false,
  webhook_enabled: false,
  default_remind_days: [7, 1, 0],
  channels: {
    smtp: { configured: false },
    feishu: { configured: false },
    webhook: { configured: false },
  },
  vault: { key_version: 1, available_versions: [1], item_count: 0 },
  app: { version: '1.0.0', public_url: 'https://testserver' },
}

const session = {
  user: {
    id: 'u1',
    email: 'user@example.invalid',
    timezone: 'Asia/Shanghai',
    created_at: '2026-12-27T00:00:00Z',
  },
  csrf_token: 'csrf-token',
  session: { expires_at: '2026-12-27T12:00:00Z', idle_expires_in_seconds: 7200, step_up_until: null },
}

function findInput(wrapper: ReturnType<typeof mount>, testId: string) {
  const node = wrapper.find(`[data-testid="${testId}"]`)
  if (node.exists() && node.element.tagName === 'INPUT') return node
  return node.find('input')
}

async function mountSettings(changePasswordImpl?: () => Promise<unknown>) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const auth = useAuthStore(pinia)
  auth.applySession(session)
  mocks.api.mockImplementation((path: string) => {
    if (path === '/settings') return Promise.resolve(settingsPayload)
    if (path === '/tags') return Promise.resolve({ items: [] })
    if (path === '/auth/change-password' && changePasswordImpl) return changePasswordImpl()
    return Promise.reject(new Error(`unexpected api call: ${path}`))
  })
  const wrapper = mount(SettingsView, {
    global: { plugins: [pinia, ElementPlus], stubs: { teleport: true } },
  })
  await flushPromises()
  return { wrapper, pinia, auth }
}

async function fillPasswordForm(
  wrapper: ReturnType<typeof mount>,
  current: string,
  next: string,
  confirm = next,
) {
  await findInput(wrapper, 'change-password-current').setValue(current)
  await findInput(wrapper, 'change-password-new').setValue(next)
  await findInput(wrapper, 'change-password-confirm').setValue(confirm)
}

describe('SettingsView change password', () => {
  const current = 'Old-Password-1234'
  const next = 'New-Password-1234'

  beforeEach(() => {
    mocks.api.mockReset()
    mocks.routerPush.mockReset()
    mocks.routerReplace.mockReset()
    localStorage.clear()
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('validates locally before sending any request', async () => {
    const { wrapper } = await mountSettings(async () => ({ changed: true, revoked_other_sessions: 0 }))
    const callsBefore = mocks.api.mock.calls.length
    await wrapper.find('[data-testid="change-password-submit"]').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('请输入当前密码')

    await fillPasswordForm(wrapper, current, 'short', 'short')
    await wrapper.find('[data-testid="change-password-submit"]').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('密码长度至少 12 位')

    await fillPasswordForm(wrapper, current, next, 'Different-Password-123')
    await wrapper.find('[data-testid="change-password-submit"]').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('两次输入的新密码不一致')

    await fillPasswordForm(wrapper, current, current, current)
    await wrapper.find('[data-testid="change-password-submit"]').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('新密码不能与当前密码相同')
    expect(mocks.api.mock.calls.slice(callsBefore).some(([path]) => path === '/auth/change-password')).toBe(false)
    wrapper.unmount()
  })

  it('changes password without any TOTP step, clears inputs, and keeps the current session', async () => {
    const { wrapper, pinia } = await mountSettings(async () => ({
      changed: true,
      revoked_other_sessions: 2,
    }))
    await fillPasswordForm(wrapper, current, next)
    await wrapper.find('[data-testid="change-password-submit"]').trigger('click')
    await flushPromises()
    expect(mocks.api).toHaveBeenCalledWith('/auth/change-password', {
      method: 'POST',
      body: { current_password: current, new_password: next },
    })
    expect(wrapper.find('[data-testid="change-password-success"]').text()).toContain('密码已修改')
    expect((findInput(wrapper, 'change-password-current').element as HTMLInputElement).value).toBe('')
    expect((findInput(wrapper, 'change-password-new').element as HTMLInputElement).value).toBe('')
    expect((findInput(wrapper, 'change-password-confirm').element as HTMLInputElement).value).toBe('')
    expect(useAuthStore(pinia).user?.email).toBe('user@example.invalid')
    expect(mocks.routerPush).not.toHaveBeenCalledWith('/login')
    wrapper.unmount()
  })

  it('shows 400 INVALID_CURRENT_PASSWORD inline without logging out', async () => {
    const { wrapper, pinia } = await mountSettings(async () => {
      throw new ApiError(400, 'INVALID_CURRENT_PASSWORD', '当前密码不正确')
    })
    await fillPasswordForm(wrapper, 'wrong-current-password', next)
    await wrapper.find('[data-testid="change-password-submit"]').trigger('click')
    await flushPromises()
    const error = wrapper.find('[data-testid="change-password-error"]')
    expect(error.exists()).toBe(true)
    expect(error.text()).toContain('当前密码不正确')
    expect(useAuthStore(pinia).user?.email).toBe('user@example.invalid')
    expect(mocks.routerPush).not.toHaveBeenCalledWith('/login')
    expect(mocks.routerReplace).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('maps 422 field details and handles 429 retry countdown', async () => {
    const validationError = new ApiError(422, 'VALIDATION_ERROR', '请求参数不合法', 'req_1', [
      { field: 'new_password', message: '密码不能包含占位符 change-me' },
    ])
    const rateError = new ApiError(429, 'RATE_LIMITED', '尝试过于频繁，请稍后再试', 'req_2')
    rateError.retryAfter = 7
    let call = 0
    const { wrapper } = await mountSettings(async () => {
      call += 1
      throw call === 1 ? validationError : rateError
    })
    await fillPasswordForm(wrapper, current, next)
    await wrapper.find('[data-testid="change-password-submit"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-testid="change-password-error"]').text()).toContain('请求参数不合法')
    expect(wrapper.text()).toContain('密码不能包含占位符 change-me')

    await wrapper.find('[data-testid="change-password-submit"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-testid="change-password-error"]').text()).toContain('尝试过于频繁')
    const submit = wrapper.find('[data-testid="change-password-submit"]')
    expect(submit.text()).toContain('7')
    expect(submit.attributes('disabled')).toBeDefined()
    wrapper.unmount()
  })

  it('switches appearance preference from settings and persists to localStorage', async () => {
    const { wrapper } = await mountSettings()
    await wrapper.find('[data-testid="theme-pref-dark"]').trigger('click')
    expect(localStorage.getItem('pms.theme')).toBe('dark')
    expect(wrapper.find('[data-testid="theme-pref-dark"]').attributes('aria-checked')).toBe('true')
    expect(wrapper.find('[data-testid="theme-current"]').text()).toContain('当前：深色')

    await wrapper.find('[data-testid="theme-pref-system"]').trigger('click')
    expect(localStorage.getItem('pms.theme')).toBe('system')
    expect(wrapper.find('[data-testid="theme-pref-system"]').attributes('aria-checked')).toBe('true')
    expect(wrapper.find('[data-testid="theme-current"]').text()).toContain('跟随系统')

    await wrapper.find('[data-testid="theme-pref-light"]').trigger('click')
    expect(localStorage.getItem('pms.theme')).toBe('light')
    wrapper.unmount()
  })

  it('shows password-only security copy without TOTP wording', async () => {
    const { wrapper } = await mountSettings()
    const text = wrapper.text()
    expect(text).toContain('密码可在本页')
    expect(text).toContain('仅保险库密文无法恢复')
    expect(text).not.toMatch(/totp|动态码|验证器/i)
    wrapper.unmount()
  })
})
