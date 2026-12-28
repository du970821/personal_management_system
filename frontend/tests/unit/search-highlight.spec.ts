import { describe, expect, it } from 'vitest'
import { highlightParts } from '@/utils/highlight'

describe('highlightParts', () => {
  it('splits matching segments case-insensitively', () => {
    const parts = highlightParts('Alpha beta ALPHA', 'alpha')
    expect(parts.map((p) => p.text).join('')).toBe('Alpha beta ALPHA')
    expect(parts.filter((p) => p.match).map((p) => p.text)).toEqual(['Alpha', 'ALPHA'])
  })

  it('returns the original text when no match is found', () => {
    expect(highlightParts('No match here', 'xyz')).toEqual([{ text: 'No match here', match: false }])
    expect(highlightParts('No match here', '')).toEqual([{ text: 'No match here', match: false }])
  })

  it('keeps HTML-like input as plain text segments', () => {
    const source = '<img src=x onerror=alert(1)> 购买记录'
    const parts = highlightParts(source, '购买')
    expect(parts.map((p) => p.text).join('')).toBe(source)
    expect(parts.some((p) => p.match && p.text === '购买')).toBe(true)
    expect(parts.every((p) => typeof p.text === 'string')).toBe(true)
  })
})
