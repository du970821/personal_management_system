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

  it('returns the AuthSession from login and lets the view apply it', async () => {
    mocks.api.mockResolvedValue(session)
    const auth = useAuthStore()
    const result = await auth.login('user@example.invalid', 'Strong-Password-123')
    expect(mocks.api).toHaveBeenCalledWith('/auth/login', {
      method: 'POST',
      body: { email: 'user@example.invalid', password: 'Strong-Password-123' },
    })
    expect(result).toEqual(session)
    expect(auth.user).toBeNull()
  })

  it('applies an AuthSession payload and exposes no TOTP state', () => {
    const auth = useAuthStore()
    auth.applySession(session)
    expect(auth.user?.email).toBe('user@example.invalid')
    expect(auth.csrfToken).toBe('csrf-token')
    expect(mocks.setCsrfToken).toHaveBeenCalledWith('csrf-token')
    expect('totp_enabled' in (auth.user || {})).toBe(false)
  })

  it('register returns the AuthSession and does not apply it by itself', async () => {
    mocks.api.mockResolvedValue(session)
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
    auth.applySession({
      ...session,
      session: { ...session.session, step_up_until: '2026-12-27T01:00:00Z' },
    })
    mocks.api.mockResolvedValueOnce({ changed: true, revoked_other_sessions: 2 })
    const result = await auth.changePassword('Old-Password-123', 'New-Password-123')
    expect(mocks.api).toHaveBeenCalledWith('/auth/change-password', {
      method: 'POST',
      body: { current_password: 'Old-Password-123', new_password: 'New-Password-123' },
    })
    expect(result).toEqual({ changed: true, revoked_other_sessions: 2 })
    expect(auth.user?.email).toBe('user@example.invalid')
    expect(auth.session?.step_up_until).toBeNull()

    mocks.api.mockRejectedValueOnce(Object.assign(new Error('当前密码不正确'), { status: 400 }))
    await expect(auth.changePassword('wrong', 'New-Password-123')).rejects.toThrow('当前密码不正确')
    expect(auth.user?.email).toBe('user@example.invalid')
    expect(auth.csrfToken).toBe('csrf-token')
  })

  it('stepUp sends only the current password and updates local step-up time', async () => {
    const auth = useAuthStore()
    auth.applySession(session)
    mocks.api.mockResolvedValueOnce({ step_up_until: '2026-12-27T01:00:00Z' })
    await auth.stepUp('password-only')
    expect(mocks.api).toHaveBeenLastCalledWith('/auth/step-up', {
      method: 'POST',
      body: { password: 'password-only' },
    })
    expect(auth.session?.step_up_until).toBe('2026-12-27T01:00:00Z')
    expect('verifyTotp' in auth).toBe(false)
  })
})
