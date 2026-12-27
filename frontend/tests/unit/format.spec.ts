import { describe, expect, it } from 'vitest'
import {
  CATEGORY_LABELS,
  daysLabel,
  formatMoney,
  isHttpUrl,
  parseRemindDays,
  safeNextPath,
} from '@/utils/format'

describe('format helpers', () => {
  it('formats money safely', () => {
    expect(formatMoney('12.50', 'CNY')).toBe('CNY 12.50')
    expect(formatMoney(null, 'CNY')).toBe('-')
  })

  it('parses and validates reminder days', () => {
    expect(parseRemindDays('7, 1,0,1')).toEqual([7, 1, 0])
    expect(() => parseRemindDays('400')).toThrow()
    expect(() => parseRemindDays('1,2,3,4,5,6')).toThrow()
  })

  it('only allows site-local next paths', () => {
    expect(safeNextPath('/purchases?x=1')).toBe('/purchases?x=1')
    expect(safeNextPath('https://evil.example/')).toBe('/')
    expect(safeNextPath('//evil.example/')).toBe('/')
    expect(safeNextPath('/login?next=/')).toBe('/')
    expect(safeNextPath('/\\evil.example/')).toBe('/')
    expect(safeNextPath('/purchases\nSet-Cookie: x=1')).toBe('/')
  })

  it('validates http urls', () => {
    expect(isHttpUrl('https://example.invalid/a')).toBe(true)
    expect(isHttpUrl('javascript:alert(1)')).toBe(false)
    expect(isHttpUrl('data:text/html,hi')).toBe(false)
  })

  it('has Chinese category labels', () => {
    expect(CATEGORY_LABELS.top).toBe('上装')
    expect(daysLabel(-1)).toContain('逾期')
  })
})
