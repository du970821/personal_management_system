import { describe, expect, it } from 'vitest'
import router from '@/router'

describe('reminder links resolve to existing frontend routes', () => {
  const id = '00000000-0000-0000-0000-000000000001'
  const links = [
    `/subscriptions?highlight=${id}`,
    `/assets?highlight=${id}`,
    `/documents?highlight=${id}`,
    `/insurance?highlight=${id}`,
    `/todos?highlight=${id}`,
  ]

  for (const link of links) {
    it(link, () => {
      const resolved = router.resolve(link)
      expect(resolved.name).not.toBe('not-found')
      expect(resolved.matched.length).toBeGreaterThan(0)
    })
  }
})
