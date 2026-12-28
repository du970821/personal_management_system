import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { computed, defineComponent, h, inject, nextTick, provide } from 'vue'
import ElementPlus from 'element-plus'
import { createPinia, setActivePinia } from 'pinia'

const mocks = vi.hoisted(() => ({
  api: vi.fn(),
  copyText: vi.fn(),
}))

vi.mock('vue-router', () => ({
  onBeforeRouteLeave: vi.fn(),
  useRoute: () => ({ path: '/vault', query: {} }),
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}))

vi.mock('@/api/http', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/http')>()
  return {
    ...actual,
    api: mocks.api,
  }
})

vi.mock('@/utils/clipboard', () => ({
  copyText: mocks.copyText,
}))

import VaultView from '@/views/VaultView.vue'
import { useAuthStore } from '@/stores/auth'

const CANARY = 'PMS_CANARY_VAULT_SECRET_DO_NOT_USE_7f3a'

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

const vaultItem = {
  id: 'item-1',
  name: 'Canary Item',
  item_type: 'api_key',
  account_label: 'acct',
  url: 'https://example.invalid',
  has_note: false,
  key_version: 1,
  tags: [],
  is_favorite: false,
  created_at: '2026-12-27T00:00:00Z',
  updated_at: '2026-12-27T00:00:00Z',
  last_revealed_at: null,
}

const TableStub = defineComponent({
  props: { data: { type: Array, default: () => [] } },
  setup(props, { slots }) {
    provide('test-table-row', computed(() => (props.data as unknown[])[0] ?? { id: '', item_type: '', is_favorite: false }))
    return () => h('div', { class: 'table-stub' }, slots.default ? slots.default() : [])
  },
})

const TableColumnStub = defineComponent({
  setup(_, { slots }) {
    const row = inject('test-table-row', computed(() => ({ id: '', item_type: '', is_favorite: false })))
    return () => h('div', { class: 'table-column-stub' }, slots.default ? slots.default({ row: row.value }) : [])
  },
})

const SelectStub = defineComponent({
  setup(_, { slots }) {
    return () => h('div', { class: 'select-stub' }, slots.default ? slots.default() : [])
  },
})

async function mountVault() {
  const pinia = createPinia()
  setActivePinia(pinia)
  useAuthStore(pinia).applySession(session)
  mocks.api.mockImplementation((path: string) => {
    if (path.startsWith('/vault/items?')) {
      return Promise.resolve({ items: [vaultItem], total: 1, page: 1, page_size: 20, total_pages: 1 })
    }
    if (path === '/vault/items/item-1/reveal') {
      return Promise.resolve({
        id: 'item-1',
        secret: CANARY,
        note: null,
        revealed_at: '2026-12-27T00:00:00Z',
        auto_hide_seconds: 30,
      })
    }
    if (path === '/tags') return Promise.resolve({ items: [] })
    return Promise.reject(new Error(`unexpected api call: ${path}`))
  })
  const wrapper = mount(VaultView, {
    global: {
      plugins: [pinia, ElementPlus],
      stubs: {
        teleport: true,
        'el-table': TableStub,
        'el-table-column': TableColumnStub,
        'el-select': SelectStub,
        'el-option': true,
      },
    },
  })
  await flushPromises()
  return wrapper
}

function findButton(wrapper: ReturnType<typeof mount>, text: string) {
  return wrapper.findAll('button').find((b) => b.text().trim() === text)
}

describe('VaultView reveal and copy', () => {
  beforeEach(() => {
    mocks.api.mockReset()
    mocks.copyText.mockReset()
    localStorage.clear()
    sessionStorage.clear()
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('copies a revealed secret and clears the local reference', async () => {
    mocks.copyText.mockResolvedValue(true)
    const wrapper = await mountVault()
    const beforeUrl = window.location.href
    await findButton(wrapper, '复制')!.trigger('click')
    await flushPromises()
    expect(mocks.api).toHaveBeenCalledWith('/vault/items/item-1/reveal', { method: 'POST' })
    expect(mocks.copyText).toHaveBeenCalledWith(CANARY)
    await nextTick()
    expect(wrapper.html()).not.toContain(CANARY)
    expect(JSON.stringify(localStorage)).not.toContain(CANARY)
    expect(JSON.stringify(sessionStorage)).not.toContain(CANARY)
    expect(window.location.href).toBe(beforeUrl)
    wrapper.unmount()
  })

  it('shows selectable plaintext when clipboard copy fails', async () => {
    mocks.copyText.mockResolvedValue(false)
    const wrapper = await mountVault()
    await findButton(wrapper, '复制')!.trigger('click')
    await flushPromises()
    await nextTick()
    const box = wrapper.find('[data-testid="reveal-secret"]')
    expect(box.exists()).toBe(true)
    expect((box.element as HTMLTextAreaElement).value).toBe(CANARY)
    expect(wrapper.text()).toContain('复制失败')
    expect(JSON.stringify(localStorage)).not.toContain(CANARY)
    expect(JSON.stringify(sessionStorage)).not.toContain(CANARY)

    await findButton(wrapper, '关闭并清空')!.trigger('click')
    await flushPromises()
    await nextTick()
    expect(wrapper.html()).not.toContain(CANARY)
    wrapper.unmount()
  })

  it('clears plaintext when the page becomes hidden', async () => {
    mocks.copyText.mockResolvedValue(false)
    const wrapper = await mountVault()
    await findButton(wrapper, '查看')!.trigger('click')
    await flushPromises()
    const showButton = findButton(wrapper, '显示')
    expect(showButton).toBeTruthy()
    await showButton!.trigger('click')
    await flushPromises()
    expect((wrapper.find('[data-testid="reveal-secret"]').element as HTMLTextAreaElement).value).toBe(CANARY)

    Object.defineProperty(document, 'hidden', { value: true, configurable: true })
    document.dispatchEvent(new Event('visibilitychange'))
    await flushPromises()
    await nextTick()
    expect(wrapper.find('[data-testid="reveal-secret"]').exists()).toBe(false)
    expect(wrapper.html()).not.toContain(CANARY)
    Object.defineProperty(document, 'hidden', { value: false, configurable: true })
    wrapper.unmount()
  })
})
