import type { LocationQuery, LocationQueryRaw } from 'vue-router'

export interface SearchNavigation {
  path: string
  query: LocationQueryRaw
  mode: 'push' | 'replace'
}

/**
 * Decide how the global topbar search input should update the search route.
 * - On any other page: debounce navigates to /search?q=... (push) when non-empty.
 * - On /search: keeps the query in sync live (replace) while preserving other
 *   query parameters such as types/tag_id/favorite, and returns null when the
 *   trimmed keyword already matches the URL.
 */
export function resolveSearchNavigation(
  path: string,
  query: LocationQuery,
  rawText: string,
): SearchNavigation | null {
  const q = rawText.trim()
  if (path === '/search') {
    const current = typeof query.q === 'string' ? query.q.trim() : ''
    if (current === q) return null
    const next: LocationQueryRaw = { ...query }
    if (q) next.q = q
    else delete next.q
    return { path: '/search', query: next, mode: 'replace' }
  }
  if (!q) return null
  return { path: '/search', query: { q }, mode: 'push' }
}
