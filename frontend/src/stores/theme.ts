import { defineStore } from 'pinia'
import {
  THEME_STORAGE_KEY,
  applyTheme,
  normalizePreference,
  readPreference,
  resolveTheme,
  systemPrefersDark,
  writePreference,
  type ResolvedTheme,
  type ThemePreference,
} from '@/utils/theme'

let mediaQuery: MediaQueryList | null = null
let mediaListener: ((event: MediaQueryListEvent) => void) | null = null
let storageListener: ((event: StorageEvent) => void) | null = null
let listenAttached = false

export const useThemeStore = defineStore('theme', {
  state: () => ({
    preference: 'system' as ThemePreference,
    resolved: 'light' as ResolvedTheme,
    systemDark: false,
    initialized: false,
  }),
  actions: {
    init() {
      if (this.initialized) return
      this.preference = readPreference()
      this.systemDark = systemPrefersDark()
      this.resolved = resolveTheme(this.preference, this.systemDark)
      applyTheme(document, this.resolved)
      this.attachListeners()
      this.initialized = true
    },
    attachListeners() {
      if (listenAttached || typeof window === 'undefined') return
      listenAttached = true
      try {
        if (typeof window.matchMedia === 'function') {
          mediaQuery = window.matchMedia('(prefers-color-scheme: dark)')
          mediaListener = (event: MediaQueryListEvent) => {
            this.systemDark = !!event.matches
            if (this.preference === 'system') {
              this.resolved = resolveTheme('system', this.systemDark)
              applyTheme(document, this.resolved)
            }
          }
          if (typeof mediaQuery.addEventListener === 'function') {
            mediaQuery.addEventListener('change', mediaListener)
          } else if (typeof mediaQuery.addListener === 'function') {
            mediaQuery.addListener(mediaListener)
          }
        }
        storageListener = (event: StorageEvent) => {
          if (event.key !== THEME_STORAGE_KEY) return
          const next = normalizePreference(event.newValue)
          if (next === this.preference) return
          this.preference = next
          this.resolved = resolveTheme(this.preference, this.systemDark)
          applyTheme(document, this.resolved)
        }
        window.addEventListener('storage', storageListener)
      } catch {
        // matchMedia/storage listeners are best-effort; theme still works in memory.
      }
    },
    setPreference(preference: ThemePreference) {
      const next = normalizePreference(preference)
      this.preference = next
      writePreference(next)
      this.systemDark = systemPrefersDark()
      this.resolved = resolveTheme(next, this.systemDark)
      applyTheme(document, this.resolved)
    },
    toggle() {
      const next: ResolvedTheme = this.resolved === 'dark' ? 'light' : 'dark'
      this.setPreference(next)
    },
    dispose() {
      try {
        if (mediaQuery && mediaListener) {
          if (typeof mediaQuery.removeEventListener === 'function') {
            mediaQuery.removeEventListener('change', mediaListener)
          } else if (typeof mediaQuery.removeListener === 'function') {
            mediaQuery.removeListener(mediaListener)
          }
        }
        if (storageListener) window.removeEventListener('storage', storageListener)
      } catch {
        // ignore
      }
      mediaQuery = null
      mediaListener = null
      storageListener = null
      listenAttached = false
      this.initialized = false
    },
  },
})
