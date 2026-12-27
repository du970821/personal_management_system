import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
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

function sessionFor(totpEnabled: boolean) {
  return {
    user: {
      id: 'u1',
      email: 'user@example.invalid',
      timezone: 'Asia/Shanghai',
      totp_enabled: totpEnabled,
      created_at: '2026-12-27T00:00:00Z',
    },
    csrf_token: 'csrf-token',
    session: {
      expires_at: '2026-12-27T12:00:00Z',
      idle_expires_in_seconds: 7200,
      step_up_until: null,
    },
  }
}

function mountDialog(totpEnabled: boolean) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const auth = useAuthStore(pinia)
  auth.applySession(sessionFor(totpEnabled))
  const wrapper = mount(StepUpDialog, {
    props: { modelValue: true },
    global: { plugins: [pinia, ElementPlus], stubs: { teleport: true } },
  })
  return { wrapper, pinia }
}

function findInput(wrapper: ReturnType<typeof mount>, testId: string) {
  const node = wrapper.find(`[data-testid="${testId}"]`)
  if (node.exists() && node.element.tagName === 'INPUT') return node
  return node.find('input')
}

describe('StepUpDialog', () => {
  beforeEach(() => {
    vi.unstubAllGlobals()
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('requires and sends the TOTP code for TOTP-enabled administrators', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ step_up_until: '2026-12-27T01:00:00Z' }))
    vi.stubGlobal('fetch', fetchMock)
    const { wrapper } = mountDialog(true)
    await flushPromises()
    expect(wrapper.find('[data-testid="stepup-code"]').exists()).toBe(true)
    await wrapper.find('[data-testid="stepup-submit"]').trigger('click')
    await flushPromises()
    expect(fetchMock).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('请输入当前密码')

    await findInput(wrapper, 'stepup-password').setValue('Strong-Password-123')
    await findInput(wrapper, 'stepup-code').setValue('123456')
    await wrapper.find('[data-testid="stepup-submit"]').trigger('click')
    await flushPromises()
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('/api/v1/auth/step-up')
    expect(JSON.parse(init.body)).toEqual({ password: 'Strong-Password-123', code: '123456' })
    expect(wrapper.emitted('success')).toBeTruthy()
    wrapper.unmount()
  })

  it('hides the code field and sends only the password for users without TOTP', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ step_up_until: '2026-12-27T01:00:00Z' }))
    vi.stubGlobal('fetch', fetchMock)
    const { wrapper } = mountDialog(false)
    await flushPromises()
    expect(wrapper.find('[data-testid="stepup-code"]').exists()).toBe(false)
    await findInput(wrapper, 'stepup-password').setValue('Strong-Password-123')
    await wrapper.find('[data-testid="stepup-submit"]').trigger('click')
    await flushPromises()
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('/api/v1/auth/step-up')
    expect(JSON.parse(init.body)).toEqual({ password: 'Strong-Password-123' })
    expect(wrapper.emitted('success')).toBeTruthy()
    wrapper.unmount()
  })

  it('requires a password before submitting', async () => {
    const fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
    const { wrapper } = mountDialog(false)
    await flushPromises()
    await wrapper.find('[data-testid="stepup-submit"]').trigger('click')
    await flushPromises()
    expect(fetchMock).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('请输入当前密码')
    wrapper.unmount()
  })
})
