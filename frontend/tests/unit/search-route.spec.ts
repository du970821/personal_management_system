import { describe, expect, it } from 'vitest'
import { resolveSearchNavigation } from '@/utils/searchRoute'

describe('global search route sync', () => {
  it('does not navigate for empty input outside /search', () => {
    expect(resolveSearchNavigation('/', {}, '   ')).toBeNull()
  })

  it('pushes to /search with a trimmed query from other pages', () => {
    expect(resolveSearchNavigation('/subscriptions', {}, '  Netflix  ')).toEqual({
      path: '/search',
      query: { q: 'Netflix' },
      mode: 'push',
    })
  })

  it('replaces the query live on /search while preserving other filters', () => {
    expect(
      resolveSearchNavigation(
        '/search',
        { q: 'Netflix', types: 'subscription', favorite: 'true' },
        '护照',
      ),
    ).toEqual({
      path: '/search',
      query: { q: '护照', types: 'subscription', favorite: 'true' },
      mode: 'replace',
    })
  })

  it('skips redundant updates when the trimmed keyword already matches the URL', () => {
    expect(resolveSearchNavigation('/search', { q: 'Netflix' }, ' Netflix ')).toBeNull()
  })

  it('removes q from /search when the input is cleared', () => {
    expect(resolveSearchNavigation('/search', { q: 'Netflix', tag_id: 't1' }, '')).toEqual({
      path: '/search',
      query: { tag_id: 't1' },
      mode: 'replace',
    })
    expect(resolveSearchNavigation('/search', { tag_id: 't1' }, '')).toBeNull()
  })
})
