import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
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

import RegisterView from '@/views/RegisterView.vue'
import { useAuthStore } from '@/stores/auth'

function jsonResponse(body: unknown, status = 200, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json', ...headers },
  })
}

function mountRegister() {
  const pinia = createPinia()
  setActivePinia(pinia)
  const wrapper = mount(RegisterView, {
    global: { plugins: [pinia, ElementPlus], stubs: { teleport: true } },
  })
  return { wrapper, pinia }
}

function findInput(wrapper: ReturnType<typeof mount>, testId: string) {
  const node = wrapper.find(`[data-testid="${testId}"]`)
  if (node.exists() && node.element.tagName === 'INPUT') return node
  return node.find('input')
}

async function fillForm(
  wrapper: ReturnType<typeof mount>,
  email: string,
  password: string,
  confirm = password,
) {
  await findInput(wrapper, 'register-email').setValue(email)
  await findInput(wrapper, 'register-password').setValue(password)
  await findInput(wrapper, 'register-confirm').setValue(confirm)
}

const session = {
  user: {
    id: 'u1',
    email: 'new@example.invalid',
    timezone: 'Asia/Shanghai',
    created_at: '2026-12-27T00:00:00Z',
  },
  csrf_token: 'csrf-token',
  session: { expires_at: '2026-12-27T12:00:00Z', idle_expires_in_seconds: 7200, step_up_until: null },
}

describe('RegisterView', () => {
  const strong = 'Strong-Password-123'

  beforeEach(() => {
    routerState.route.query = {}
    routerState.push.mockReset()
    routerState.replace.mockReset()
    localStorage.clear()
    sessionStorage.clear()
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('blocks local validation errors without calling the API', async () => {
    const fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
    const { wrapper } = mountRegister()
    await wrapper.find('[data-testid="register-submit"]').trigger('click')
    await flushPromises()
    expect(fetchMock).not.toHaveBeenCalled()
    expect(wrapper.find('[data-testid="register-error"]').exists()).toBe(true)

    await fillForm(wrapper, 'not-an-email', 'short', 'short')
    await wrapper.find('[data-testid="register-submit"]').trigger('click')
    await flushPromises()
    expect(fetchMock).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('邮箱格式不合法')
    expect(wrapper.text()).toContain('密码长度至少 12 位')

    await fillForm(wrapper, 'user@example.invalid', strong, 'Different-Password-123')
    await wrapper.find('[data-testid="register-submit"]').trigger('click')
    await flushPromises()
    expect(fetchMock).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('两次输入的密码不一致')

    await fillForm(wrapper, 'user@example.invalid', 'Abcdefgh-change-me-123')
    await wrapper.find('[data-testid="register-submit"]').trigger('click')
    await flushPromises()
    expect(fetchMock).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('change-me')
    wrapper.unmount()
  })

  it('registers directly into a session and routes into the app', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(session, 201))
    vi.stubGlobal('fetch', fetchMock)
    const { wrapper, pinia } = mountRegister()
    await fillForm(wrapper, ' New@Example.Invalid ', strong)
    await wrapper.find('[data-testid="register-submit"]').trigger('click')
    await flushPromises()
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('/api/v1/auth/register')
    expect(init.method).toBe('POST')
    expect(JSON.parse(init.body)).toEqual({
      email: 'new@example.invalid',
      password: strong,
    })
    expect(routerState.replace).toHaveBeenCalledWith('/')
    expect(routerState.push).not.toHaveBeenCalled()
    const auth = useAuthStore(pinia)
    expect(auth.user?.email).toBe('new@example.invalid')
    expect(auth.csrfToken).toBe('csrf-token')
    expect(localStorage.length).toBe(0)
    expect(sessionStorage.length).toBe(0)
    expect(JSON.stringify(localStorage)).not.toContain(strong)
    expect(JSON.stringify(sessionStorage)).not.toContain(strong)
    expect(wrapper.html()).not.toContain(strong)
    expect(wrapper.text()).not.toMatch(/totp|动态码|验证器/i)
    wrapper.unmount()
  })

  it('supports a safe next path after registration', async () => {
    routerState.route.query = { next: '/vault' }
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(session, 201))
    vi.stubGlobal('fetch', fetchMock)
    const { wrapper } = mountRegister()
    await fillForm(wrapper, 'new@example.invalid', strong)
    await wrapper.find('[data-testid="register-submit"]').trigger('click')
    await flushPromises()
    expect(routerState.replace).toHaveBeenCalledWith('/vault')
    wrapper.unmount()
  })

  it('shows a clear error on duplicate email 409 and preserves the email input', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse(
        {
          error: {
            code: 'EMAIL_ALREADY_REGISTERED',
            message: '该邮箱已注册',
            details: null,
            request_id: 'req_2',
          },
        },
        409,
      ),
    )
    vi.stubGlobal('fetch', fetchMock)
    const { wrapper } = mountRegister()
    await fillForm(wrapper, 'dup@example.invalid', strong)
    await wrapper.find('[data-testid="register-submit"]').trigger('click')
    await flushPromises()
    const error = wrapper.find('[data-testid="register-error"]')
    expect(error.exists()).toBe(true)
    expect(error.text()).toContain('该邮箱已注册')
    expect(routerState.push).not.toHaveBeenCalled()
    expect(routerState.replace).not.toHaveBeenCalled()
    expect((findInput(wrapper, 'register-email').element as HTMLInputElement).value).toBe('dup@example.invalid')
    wrapper.unmount()
  })

  it('maps 422 field details and 429 retry countdown', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        jsonResponse(
          {
            error: {
              code: 'VALIDATION_ERROR',
              message: '请求参数不合法',
              details: [{ field: 'password', message: '密码不能包含占位符 change-me' }],
              request_id: 'req_3',
            },
          },
          422,
        ),
      )
      .mockResolvedValueOnce(
        jsonResponse(
          {
            error: {
              code: 'RATE_LIMITED',
              message: '尝试过于频繁，请稍后再试',
              details: null,
              request_id: 'req_4',
            },
          },
          429,
          { 'Retry-After': '8' },
        ),
      )
    vi.stubGlobal('fetch', fetchMock)
    const { wrapper } = mountRegister()
    await fillForm(wrapper, 'user@example.invalid', strong)
    await wrapper.find('[data-testid="register-submit"]').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('密码不能包含占位符 change-me')
    expect(wrapper.find('[data-testid="register-error"]').text()).toContain('请求参数不合法')

    await wrapper.find('[data-testid="register-submit"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-testid="register-error"]').text()).toContain('尝试过于频繁')
    const submit = wrapper.find('[data-testid="register-submit"]')
    expect(submit.text()).toContain('8')
    expect(submit.attributes('disabled')).toBeDefined()
    wrapper.unmount()
  })

  it('navigates back to login', async () => {
    const { wrapper } = mountRegister()
    await wrapper.find('[data-testid="register-login-link"]').trigger('click')
    expect(routerState.push).toHaveBeenCalledWith('/login')
    wrapper.unmount()
  })
})
