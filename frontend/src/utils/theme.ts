export type ThemePreference = 'system' | 'light' | 'dark'
export type ResolvedTheme = 'light' | 'dark'

export const THEME_STORAGE_KEY = 'pms.theme'
export const THEME_BG_FALLBACK: Record<ResolvedTheme, string> = {
  light: '#F4F5FB',
  dark: '#070C18',
}

const VALID: ThemePreference[] = ['system', 'light', 'dark']

export function normalizePreference(value: unknown): ThemePreference {
  return typeof value === 'string' && (VALID as string[]).includes(value)
    ? (value as ThemePreference)
    : 'system'
}

export function resolveTheme(preference: ThemePreference, systemDark: boolean): ResolvedTheme {
  if (preference === 'light') return 'light'
  if (preference === 'dark') return 'dark'
  return systemDark ? 'dark' : 'light'
}

export function systemPrefersDark(): boolean {
  try {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return false
    return window.matchMedia('(prefers-color-scheme: dark)').matches === true
  } catch {
    return false
  }
}

export function readPreference(storage?: Storage): ThemePreference {
  try {
    const target = storage ?? (typeof window !== 'undefined' ? window.localStorage : undefined)
    if (!target) return 'system'
    return normalizePreference(target.getItem(THEME_STORAGE_KEY))
  } catch {
    return 'system'
  }
}

export function writePreference(preference: ThemePreference, storage?: Storage): void {
  try {
    const target = storage ?? (typeof window !== 'undefined' ? window.localStorage : undefined)
    if (!target) return
    target.setItem(THEME_STORAGE_KEY, normalizePreference(preference))
  } catch {
    // localStorage may be unavailable (private mode / quota); preference still updates in memory.
  }
}

export function applyTheme(doc: Document, resolved: ResolvedTheme): void {
  if (!doc) return
  const root = doc.documentElement
  if (!root) return
  root.setAttribute('data-theme', resolved)
  root.style.colorScheme = resolved
  root.style.backgroundColor = THEME_BG_FALLBACK[resolved]
}
