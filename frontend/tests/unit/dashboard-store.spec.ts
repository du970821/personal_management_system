import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import type { Dashboard } from '@/api/types'

const mocks = vi.hoisted(() => ({
  api: vi.fn(),
}))

vi.mock('@/api/http', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/http')>()
  return { ...actual, api: mocks.api }
})

import { useAuthStore } from '@/stores/auth'
import { useDashboardStore } from '@/stores/dashboard'

const session = {
  user: {
    id: 'u1',
    email: 'user@example.invalid',
    timezone: 'Asia/Shanghai',
    created_at: '2026-12-27T00:00:00Z',
  },
  csrf_token: 'csrf-token',
  session: { expires_at: '2026-12-27T12:00:00Z', idle_expire_in_seconds: 7200, step_up_until: null },
}

const dashboardPayload: Dashboard = {
  counts: { open_todos: 3, vault_items: 2, insurance_policies: 1 },
  upcoming: [
    { type: 'subscription', id: 's1', title: '订阅：A', date: '2026-12-20', days_until: 2, link: '/subscriptions' },
    { type: 'todo', id: 't1', title: '待办：B', date: '2026-12-18', days_until: 0, link: '/todos' },
  ],
  recent: [],
}

function setup() {
  const pinia = createPinia()
  setActivePinia(pinia)
  const auth = useAuthStore(pinia)
  auth.applySession({
    user: session.user,
    csrf_token: session.csrf_token,
    session: {
      expires_at: session.session.expires_at,
      idle_expires_in_seconds: session.session.idle_expire_in_seconds,
      step_up_until: null,
    },
  })
  return { pinia, auth, store: useDashboardStore(pinia) }
}

describe('dashboard store', () => {
  beforeEach(() => {
    mocks.api.mockReset()
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('deduplicates in-flight requests and caches results', async () => {
    let resolveFetch: ((value: Dashboard) => void) | undefined
    mocks.api.mockReturnValue(
      new Promise<Dashboard>((resolve) => {
        resolveFetch = resolve
      }),
    )
    const { store } = setup()
    const first = store.ensureFresh()
    const second = store.ensureFresh()
    expect(mocks.api).toHaveBeenCalledTimes(1)
    expect(mocks.api).toHaveBeenCalledWith('/dashboard?days=30')
    resolveFetch?.(dashboardPayload)
    await Promise.all([first, second])
    expect(store.data?.counts.open_todos).toBe(3)
    expect(store.error).toBe('')
    await store.ensureFresh()
    expect(mocks.api).toHaveBeenCalledTimes(1)
    await store.ensureFresh(30_000, true)
    expect(mocks.api).toHaveBeenCalledTimes(2)
  })

  it('keeps old data when refresh fails and exposes the error', async () => {
    mocks.api.mockResolvedValueOnce(dashboardPayload)
    const { store } = setup()
    await store.ensureFresh()
    expect(store.data).not.toBeNull()
    mocks.api.mockRejectedValueOnce(new Error('网络错误'))
    await store.refresh(true)
    expect(store.data?.counts.open_todos).toBe(3)
    expect(store.error).toBe('网络错误')
    expect(store.loading).toBe(false)
  })

  it('removes upcoming items and decrements open todos', async () => {
    mocks.api.mockResolvedValueOnce(dashboardPayload)
    const { store } = setup()
    await store.ensureFresh()
    store.removeUpcoming('todo', 't1')
    store.decrementOpenTodos()
    expect(store.data?.upcoming.find((item) => item.id === 't1')).toBeUndefined()
    expect(store.data?.counts.open_todos).toBe(2)
    expect(store.badges.todos).toBe(2)
    expect(store.badges.subscriptions).toBe(1)
  })

  it('clears data when the owner changes and on reset', async () => {
    mocks.api.mockResolvedValue(dashboardPayload)
    const { store, auth } = setup()
    await store.ensureFresh()
    expect(store.data).not.toBeNull()
    auth.applySession({
      user: { ...session.user, id: 'u2', email: 'other@example.invalid' },
      csrf_token: 'csrf-2',
      session: {
        expires_at: session.session.expires_at,
        idle_expires_in_seconds: session.session.idle_expire_in_seconds,
        step_up_until: null,
      },
    })
    await store.ensureFresh()
    expect(store.ownerId).toBe('u2')
    expect(store.data).not.toBeNull()
    store.reset()
    expect(store.data).toBeNull()
    expect(store.ownerId).toBeNull()
    expect(store.error).toBe('')
    expect(store.fetchedAt).toBe(0)
  })
})
