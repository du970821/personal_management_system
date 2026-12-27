import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { nextTick } from 'vue'
import ElementPlus from 'element-plus'
import { createPinia, setActivePinia } from 'pinia'

const routerState = vi.hoisted(() => ({
  route: { query: {} as Record<string, string> },
  push: vi.fn(),
  replace: vi.fn(),
}))

vi.mock('vue-router', () => ({
  useRoute: () => routerState.route,
  useRouter: () => ({ push: routerState.push, replace: routerState.replace }),
}))

import LoginView from '@/views/LoginView.vue'
import { useAuthStore } from '@/stores/auth'

function jsonResponse(body: unknown, status = 200, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json', ...headers },
  })
}

function mountLogin() {
  const pinia = createPinia()
  setActivePinia(pinia)
  const wrapper = mount(LoginView, {
    global: { plugins: [pinia, ElementPlus], stubs: { teleport: true } },
  })
  return { wrapper, pinia }
}

function findInput(wrapper: ReturnType<typeof mount>, testId: string) {
  const node = wrapper.find(`[data-testid="${testId}"]`)
  if (node.exists() && node.element.tagName === 'INPUT') return node
  return node.find('input')
}

const session = {
  user: {
    id: 'u1',
    email: 'user@example.invalid',
    timezone: 'Asia/Shanghai',
    totp_enabled: false,
    created_at: '2026-12-27T00:00:00Z',
  },
  csrf_token: 'csrf-token',
  session: { expires_at: '2026-12-27T12:00:00Z', idle_expires_in_seconds: 7200, step_up_until: null },
}

describe('LoginView', () => {
  beforeEach(() => {
    routerState.route.query = {}
    routerState.push.mockReset()
    routerState.replace.mockReset()
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('shows the register entry and navigates to /register', async () => {
    const { wrapper } = mountLogin()
    const link = wrapper.find('[data-testid="register-link"]')
    expect(link.exists()).toBe(true)
    expect(link.text()).toContain('注册')
    await link.trigger('click')
    expect(routerState.push).toHaveBeenCalledWith('/register')
    wrapper.unmount()
  })

  it('prefills email and shows the registered success notice from query params', async () => {
    routerState.route.query = { email: 'prefill@example.invalid', registered: '1' }
    const { wrapper } = mountLogin()
    await nextTick()
    expect((findInput(wrapper, 'login-email').element as HTMLInputElement).value).toBe(
      'prefill@example.invalid',
    )
    expect(wrapper.find('[data-testid="login-success"]').text()).toContain('注册成功')
    wrapper.unmount()
  })

  it('logs a password-only user directly into the app without a TOTP step', async () => {
    routerState.route.query = { next: '/settings' }
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ mfa_required: false, ...session }))
    vi.stubGlobal('fetch', fetchMock)
    const { wrapper, pinia } = mountLogin()
    await findInput(wrapper, 'login-email').setValue('user@example.invalid')
    await findInput(wrapper, 'login-password').setValue('Strong-Password-123')
    await wrapper.find('[data-testid="login-submit"]').trigger('click')
    await flushPromises()
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('/api/v1/auth/login')
    expect(JSON.parse(init.body)).toEqual({
      email: 'user@example.invalid',
      password: 'Strong-Password-123',
    })
    expect(routerState.replace).toHaveBeenCalledWith('/settings')
    expect(wrapper.find('[data-testid="login-code"]').exists()).toBe(false)
    const auth = useAuthStore(pinia)
    expect(auth.user?.email).toBe('user@example.invalid')
    wrapper.unmount()
  })

  it('keeps the administrator on the TOTP step', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue(jsonResponse({ mfa_required: true, expires_in: 300 }))
    vi.stubGlobal('fetch', fetchMock)
    const { wrapper, pinia } = mountLogin()
    await findInput(wrapper, 'login-email').setValue('admin@pms.local')
    await findInput(wrapper, 'login-password').setValue('Strong-Password-123')
    await wrapper.find('[data-testid="login-submit"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-testid="login-code"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="login-verify"]').exists()).toBe(true)
    expect(routerState.replace).not.toHaveBeenCalled()
    expect(useAuthStore(pinia).user).toBeNull()
    wrapper.unmount()
  })

  it('shows rate-limit countdown and disables submit on 429', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse(
        {
          error: {
            code: 'RATE_LIMITED',
            message: '尝试过于频繁，请稍后再试',
            details: null,
            request_id: 'req_1',
          },
        },
        429,
        { 'Retry-After': '12' },
      ),
    )
    vi.stubGlobal('fetch', fetchMock)
    const { wrapper } = mountLogin()
    await findInput(wrapper, 'login-email').setValue('user@example.invalid')
    await findInput(wrapper, 'login-password').setValue('Strong-Password-123')
    await wrapper.find('[data-testid="login-submit"]').trigger('click')
    await flushPromises()
    const submit = wrapper.find('[data-testid="login-submit"]')
    expect(submit.text()).toContain('12')
    expect(submit.attributes('disabled')).toBeDefined()
    expect(wrapper.text()).toContain('尝试过于频繁')
    wrapper.unmount()
  })
})
