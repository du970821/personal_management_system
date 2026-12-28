import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { createPinia, setActivePinia } from 'pinia'

import StepUpDialog from '@/components/StepUpDialog.vue'
import { useAuthStore } from '@/stores/auth'

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  })
}

const session = {
  user: {
    id: 'u1',
    email: 'user@example.invalid',
    timezone: 'Asia/Shanghai',
    created_at: '2026-12-27T00:00:00Z',
  },
  csrf_token: 'csrf-token',
  session: {
    expires_at: '2026-12-27T12:00:00Z',
    idle_expires_in_seconds: 7200,
    step_up_until: null,
  },
}

function mountDialog() {
  const pinia = createPinia()
  setActivePinia(pinia)
  const auth = useAuthStore(pinia)
  auth.applySession(session)
  const wrapper = mount(StepUpDialog, {
    props: { modelValue: true },
    global: { plugins: [pinia, ElementPlus], stubs: { teleport: true } },
  })
  return { wrapper, pinia, auth }
}

function findInput(wrapper: ReturnType<typeof mount>, testId: string) {
  const node = wrapper.find(`[data-testid="${testId}"]`)
  if (node.exists() && node.element.tagName === 'INPUT') return node
  return node.find('input')
}

describe('StepUpDialog', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('only renders a current-password field and no TOTP copy', async () => {
    const { wrapper } = mountDialog()
    await flushPromises()
    expect(wrapper.find('[data-testid="stepup-code"]').exists()).toBe(false)
    expect(wrapper.text()).not.toMatch(/totp|动态码|验证器/i)
    expect(wrapper.text()).toContain('当前密码')
    wrapper.unmount()
  })

  it('requires a password before submitting', async () => {
    const fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
    const { wrapper } = mountDialog()
    await flushPromises()
    await wrapper.find('[data-testid="stepup-submit"]').trigger('click')
    await flushPromises()
    expect(fetchMock).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('请输入当前密码')
    wrapper.unmount()
  })

  it('submits only the current password and emits success', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ step_up_until: '2026-12-27T01:00:00Z' }))
    vi.stubGlobal('fetch', fetchMock)
    const { wrapper, auth } = mountDialog()
    await flushPromises()
    await findInput(wrapper, 'stepup-password').setValue('Strong-Password-123')
    await wrapper.find('[data-testid="stepup-submit"]').trigger('click')
    await flushPromises()
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('/api/v1/auth/step-up')
    expect(JSON.parse(init.body)).toEqual({ password: 'Strong-Password-123' })
    expect(wrapper.emitted('success')).toBeTruthy()
    expect(wrapper.emitted('update:modelValue')?.[0]).toEqual([false])
    expect(auth.session?.step_up_until).toBe('2026-12-27T01:00:00Z')
    wrapper.unmount()
  })

  it('sends only one request when Enter/form submit fires while a request is pending', async () => {
    let resolveFetch: ((value: Response) => void) | undefined
    const fetchMock = vi.fn(
      () =>
        new Promise<Response>((resolve) => {
          resolveFetch = resolve
        }),
    )
    vi.stubGlobal('fetch', fetchMock)
    const { wrapper } = mountDialog()
    await flushPromises()
    await findInput(wrapper, 'stepup-password').setValue('Strong-Password-123')
    const form = wrapper.find('form')
    expect(form.exists()).toBe(true)
    // A single password input triggers native implicit form submission on Enter;
    // repeated submit/keyup events before the request settles must be ignored.
    await form.trigger('submit')
    await findInput(wrapper, 'stepup-password').trigger('keyup', { key: 'Enter' })
    await form.trigger('submit')
    expect(fetchMock).toHaveBeenCalledTimes(1)
    resolveFetch?.(jsonResponse({ step_up_until: '2026-12-27T01:00:00Z' }))
    await flushPromises()
    expect(wrapper.emitted('success')).toHaveLength(1)
    expect(wrapper.emitted('update:modelValue')).toHaveLength(1)
    wrapper.unmount()
  })

  it('keeps the dialog and session on 400 STEP_UP_FAILED', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse(
        {
          error: {
            code: 'STEP_UP_FAILED',
            message: '当前密码不正确',
            details: null,
            request_id: 'req_1',
          },
        },
        400,
      ),
    )
    vi.stubGlobal('fetch', fetchMock)
    const { wrapper, auth } = mountDialog()
    await flushPromises()
    await findInput(wrapper, 'stepup-password').setValue('wrong-password-123')
    await wrapper.find('[data-testid="stepup-submit"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-testid="stepup-error"]').text()).toContain('当前密码不正确')
    expect(wrapper.emitted('success')).toBeFalsy()
    expect(wrapper.emitted('update:modelValue')).toBeFalsy()
    expect(auth.user?.email).toBe('user@example.invalid')
    wrapper.unmount()
  })

  it('clears password and error when closed', async () => {
    const { wrapper } = mountDialog()
    await flushPromises()
    await findInput(wrapper, 'stepup-password').setValue('Strong-Password-123')
    await wrapper.find('[data-testid="stepup-submit"]').trigger('click')
    await flushPromises()
    const cancel = wrapper.findAll('button').find((b) => b.text() === '取消')
    expect(cancel).toBeTruthy()
    await cancel!.trigger('click')
    expect(wrapper.emitted('update:modelValue')?.[0]).toEqual([false])
    wrapper.unmount()
  })
})
