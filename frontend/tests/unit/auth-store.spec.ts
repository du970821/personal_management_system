import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

const mocks = vi.hoisted(() => ({
  api: vi.fn(),
  setCsrfToken: vi.fn(),
}))

vi.mock('@/api/http', () => ({
  api: mocks.api,
  setCsrfToken: mocks.setCsrfToken,
}))

import { useAuthStore } from '@/stores/auth'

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

describe('auth store', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    mocks.api.mockReset()
    mocks.setCsrfToken.mockReset()
  })

  it('returns the login union without applying an admin MFA challenge', async () => {
    mocks.api.mockResolvedValue({ mfa_required: true, expires_in: 300 })
    const auth = useAuthStore()
    const result = await auth.login('user@example.invalid', 'Strong-Password-123')
    expect(mocks.api).toHaveBeenCalledWith('/auth/login', {
      method: 'POST',
      body: { email: 'user@example.invalid', password: 'Strong-Password-123' },
    })
    expect(result).toEqual({ mfa_required: true, expires_in: 300 })
    expect(auth.user).toBeNull()
  })

  it('supports applying a password-only login session from the returned payload', async () => {
    mocks.api.mockResolvedValue({ mfa_required: false, ...session })
    const auth = useAuthStore()
    const result = await auth.login('user@example.invalid', 'Strong-Password-123')
    expect(result.mfa_required).toBe(false)
    if (result.mfa_required === false) auth.applySession(result)
    expect(auth.user?.email).toBe('user@example.invalid')
    expect(auth.csrfToken).toBe('csrf-token')
    expect(mocks.setCsrfToken).toHaveBeenCalledWith('csrf-token')
  })

  it('register only calls the register endpoint and does not create a session', async () => {
    mocks.api.mockResolvedValue({ user: session.user })
    const auth = useAuthStore()
    const result = await auth.register('new@example.invalid', 'Strong-Password-123')
    expect(mocks.api).toHaveBeenCalledWith('/auth/register', {
      method: 'POST',
      body: { email: 'new@example.invalid', password: 'Strong-Password-123' },
    })
    expect(result.user.email).toBe('user@example.invalid')
    expect(auth.user).toBeNull()
    expect(auth.csrfToken).toBe('')
  })

  it('changePassword uses the expected endpoint and body and keeps session state on failure', async () => {
    const auth = useAuthStore()
    auth.applySession(session)
    mocks.api.mockResolvedValueOnce({ changed: true, revoked_other_sessions: 2 })
    const result = await auth.changePassword('Old-Password-123', 'New-Password-123')
    expect(mocks.api).toHaveBeenCalledWith('/auth/change-password', {
      method: 'POST',
      body: { current_password: 'Old-Password-123', new_password: 'New-Password-123' },
    })
    expect(result).toEqual({ changed: true, revoked_other_sessions: 2 })
    expect(auth.user?.email).toBe('user@example.invalid')

    mocks.api.mockRejectedValueOnce(Object.assign(new Error('当前密码不正确'), { status: 400 }))
    await expect(auth.changePassword('wrong', 'New-Password-123')).rejects.toThrow('当前密码不正确')
    expect(auth.user?.email).toBe('user@example.invalid')
    expect(auth.csrfToken).toBe('csrf-token')
  })

  it('stepUp sends code only when provided and updates local step-up time', async () => {
    const auth = useAuthStore()
    auth.applySession(session)
    mocks.api.mockResolvedValueOnce({ step_up_until: '2026-12-27T01:00:00Z' })
    await auth.stepUp('password-only')
    expect(mocks.api).toHaveBeenLastCalledWith('/auth/step-up', {
      method: 'POST',
      body: { password: 'password-only' },
    })
    expect(auth.session?.step_up_until).toBe('2026-12-27T01:00:00Z')

    mocks.api.mockResolvedValueOnce({ step_up_until: '2026-12-27T01:05:00Z' })
    await auth.stepUp('password', '123456')
    expect(mocks.api).toHaveBeenLastCalledWith('/auth/step-up', {
      method: 'POST',
      body: { password: 'password', code: '123456' },
    })
  })
})
