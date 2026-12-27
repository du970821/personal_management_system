import { afterEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import router from '@/router'

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  })
}

describe('router auth routes', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('registers /register as a public route', () => {
    const register = router.getRoutes().find((r) => r.path === '/register')
    expect(register).toBeTruthy()
    expect(register?.name).toBe('register')
    expect(register?.meta.public).toBe(true)
    expect(router.getRoutes().find((r) => r.path === '/login')?.meta.public).toBe(true)
  })

  it('redirects authenticated users away from /login and /register', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse({
        user: {
          id: 'u1',
          email: 'user@example.invalid',
          timezone: 'Asia/Shanghai',
          totp_enabled: false,
          created_at: '2026-12-27T00:00:00Z',
        },
        csrf_token: 'csrf-token',
        session: {
          expires_at: '2026-12-27T12:00:00Z',
          idle_expires_in_seconds: 7200,
          step_up_until: null,
        },
      }),
    )
    vi.stubGlobal('fetch', fetchMock)
    setActivePinia(createPinia())
    await router.push('/login')
    expect(router.currentRoute.value.path).toBe('/')
    await router.push('/register?next=/settings')
    expect(router.currentRoute.value.path).toBe('/settings')
  })

  it('allows public /register and redirects protected routes to login when unauthenticated', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse(
        {
          error: {
            code: 'UNAUTHENTICATED',
            message: '未登录或登录已失效',
            details: null,
            request_id: 'req_1',
          },
        },
        401,
      ),
    )
    vi.stubGlobal('fetch', fetchMock)
    setActivePinia(createPinia())
    await router.push('/register')
    expect(router.currentRoute.value.path).toBe('/register')
    await router.push('/settings')
    expect(router.currentRoute.value.path).toBe('/login')
    expect(router.currentRoute.value.query.next).toBe('/settings')
  })
})
