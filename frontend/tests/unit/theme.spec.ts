import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import {
  THEME_STORAGE_KEY,
  applyTheme,
  normalizePreference,
  readPreference,
  resolveTheme,
  writePreference,
} from '@/utils/theme'
import { useThemeStore } from '@/stores/theme'
import ThemeToggle from '@/components/ThemeToggle.vue'
import AppearanceSelector from '@/components/AppearanceSelector.vue'
import { nextTick } from 'vue'

interface FakeMedia {
  matches: boolean
  listeners: Array<(event: { matches: boolean }) => void>
  addEventListener: (type: string, cb: (event: { matches: boolean }) => void) => void
  removeEventListener: (type: string, cb: (event: { matches: boolean }) => void) => void
  setDark: (dark: boolean) => void
}

function installMatchMedia(initialDark: boolean): FakeMedia {
  const media: FakeMedia = {
    matches: initialDark,
    listeners: [],
    addEventListener(_type, cb) {
      this.listeners.push(cb)
    },
    removeEventListener(_type, cb) {
      this.listeners = this.listeners.filter((item) => item !== cb)
    },
    setDark(dark: boolean) {
      this.matches = dark
      for (const cb of this.listeners) cb({ matches: dark })
    },
  }
  vi.stubGlobal('matchMedia', vi.fn(() => media))
  return media
}

function setupStore() {
  const pinia = createPinia()
  setActivePinia(pinia)
  return { pinia, store: useThemeStore(pinia) }
}

describe('theme pure functions', () => {
  it('normalizes invalid or missing preferences to system', () => {
    expect(normalizePreference('light')).toBe('light')
    expect(normalizePreference('dark')).toBe('dark')
    expect(normalizePreference('system')).toBe('system')
    expect(normalizePreference('auto')).toBe('system')
    expect(normalizePreference(null)).toBe('system')
    expect(normalizePreference(undefined)).toBe('system')
  })

  it('resolves manual preference over system and system follows matchMedia', () => {
    expect(resolveTheme('light', true)).toBe('light')
    expect(resolveTheme('dark', false)).toBe('dark')
    expect(resolveTheme('system', true)).toBe('dark')
    expect(resolveTheme('system', false)).toBe('light')
  })

  it('reads and writes localStorage with try/catch fallbacks', () => {
    localStorage.clear()
    expect(readPreference()).toBe('system')
    writePreference('dark')
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe('dark')
    localStorage.setItem(THEME_STORAGE_KEY, 'bogus')
    expect(readPreference()).toBe('system')
    const broken = {
      getItem: () => {
        throw new Error('denied')
      },
      setItem: () => {
        throw new Error('denied')
      },
    } as unknown as Storage
    expect(readPreference(broken)).toBe('system')
    expect(() => writePreference('light', broken)).not.toThrow()
  })

  it('applies theme attributes, color-scheme and fallback background', () => {
    const root = document.documentElement
    applyTheme(document, 'dark')
    expect(root.getAttribute('data-theme')).toBe('dark')
    expect(root.style.colorScheme).toBe('dark')
    expect(root.style.backgroundColor).toBe('rgb(7, 12, 24)')
    applyTheme(document, 'light')
    expect(root.getAttribute('data-theme')).toBe('light')
    expect(root.style.colorScheme).toBe('light')
  })
})

describe('theme store', () => {
  beforeEach(() => {
    localStorage.clear()
    document.documentElement.removeAttribute('data-theme')
    vi.unstubAllGlobals()
  })

  afterEach(() => {
    const pinia = createPinia()
    setActivePinia(pinia)
    useThemeStore(pinia).dispose()
    vi.unstubAllGlobals()
  })

  it('initializes system preference from matchMedia for light and dark', () => {
    installMatchMedia(true)
    const { store } = setupStore()
    store.init()
    expect(store.preference).toBe('system')
    expect(store.resolved).toBe('dark')
    expect(document.documentElement.getAttribute('data-theme')).toBe('dark')
    store.dispose()
  })

  it('stored light/dark overrides system while system follows it', () => {
    installMatchMedia(true)
    localStorage.setItem(THEME_STORAGE_KEY, 'light')
    const { store } = setupStore()
    store.init()
    expect(store.resolved).toBe('light')
    expect(document.documentElement.getAttribute('data-theme')).toBe('light')
    store.dispose()

    installMatchMedia(true)
    localStorage.setItem(THEME_STORAGE_KEY, 'system')
    const second = setupStore()
    second.store.init()
    expect(second.store.resolved).toBe('dark')
    second.store.dispose()
  })

  it('follows system changes only in system mode and writes manual preferences', () => {
    const media = installMatchMedia(false)
    const { store } = setupStore()
    store.init()
    expect(store.resolved).toBe('light')
    media.setDark(true)
    expect(store.resolved).toBe('dark')
    expect(document.documentElement.getAttribute('data-theme')).toBe('dark')
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBeNull()

    store.setPreference('light')
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe('light')
    media.setDark(true)
    expect(store.resolved).toBe('light')
    media.setDark(false)
    expect(store.resolved).toBe('light')

    store.setPreference('system')
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe('system')
    expect(store.resolved).toBe('light')
    media.setDark(true)
    expect(store.resolved).toBe('dark')
    store.dispose()
  })

  it('toggles from system to opposite manual theme and then flips', () => {
    installMatchMedia(false)
    const { store } = setupStore()
    store.init()
    store.toggle()
    expect(store.preference).toBe('dark')
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe('dark')
    store.toggle()
    expect(store.preference).toBe('light')
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe('light')
    store.dispose()
  })

  it('still switches when localStorage throws', () => {
    installMatchMedia(false)
    const originalSet = Storage.prototype.setItem
    Storage.prototype.setItem = () => {
      throw new Error('quota exceeded')
    }
    const { store } = setupStore()
    try {
      store.init()
      expect(store.resolved).toBe('light')
      expect(() => store.toggle()).not.toThrow()
      expect(store.resolved).toBe('dark')
      expect(document.documentElement.getAttribute('data-theme')).toBe('dark')
    } finally {
      Storage.prototype.setItem = originalSet
      store.dispose()
    }
  })
})

describe('theme controls', () => {
  beforeEach(() => {
    localStorage.clear()
    vi.unstubAllGlobals()
  })

  it('ThemeToggle updates aria-label and persists on click', async () => {
    installMatchMedia(false)
    const pinia = createPinia()
    setActivePinia(pinia)
    const store = useThemeStore(pinia)
    store.init()
    const wrapper = mount(ThemeToggle, { global: { plugins: [pinia] } })
    const button = wrapper.find('[data-testid="theme-toggle"]')
    expect(button.attributes('aria-label')).toBe('切换到深色主题')
    await button.trigger('click')
    await nextTick()
    expect(store.resolved).toBe('dark')
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe('dark')
    expect(button.attributes('aria-label')).toBe('切换到浅色主题')
    expect(document.documentElement.getAttribute('data-theme')).toBe('dark')
    wrapper.unmount()
    store.dispose()
  })

  it('AppearanceSelector synchronizes system/light/dark with store and storage', async () => {
    installMatchMedia(false)
    const pinia = createPinia()
    setActivePinia(pinia)
    const store = useThemeStore(pinia)
    store.init()
    const wrapper = mount(AppearanceSelector, {
      props: { preference: store.preference },
      global: { plugins: [pinia] },
    })
    await wrapper.find('[data-testid="theme-pref-dark"]').trigger('click')
    expect(wrapper.emitted('select')?.[0]).toEqual(['dark'])
    store.setPreference('dark')
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe('dark')
    await wrapper.setProps({ preference: store.preference })
    expect(wrapper.find('[data-testid="theme-pref-dark"]').attributes('aria-checked')).toBe('true')
    await wrapper.find('[data-testid="theme-pref-system"]').trigger('click')
    store.setPreference('system')
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe('system')
    expect(store.resolved).toBe('light')
    wrapper.unmount()
    store.dispose()
  })
})
