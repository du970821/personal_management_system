import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import process from 'node:process'
import { contrastRatio } from '@/utils/color'

const root = `${process.cwd()}/`
const tokensCss = readFileSync(`${root}src/styles/tokens.css`, 'utf8')
const elementPlusCss = readFileSync(`${root}src/styles/element-plus.css`, 'utf8')
const mainCss = readFileSync(`${root}src/styles/main.css`, 'utf8')
const otherCss = [mainCss, elementPlusCss].join('\n')

function section(selector: string): string {
  const start = tokensCss.indexOf(selector)
  if (start < 0) throw new Error(`missing selector ${selector}`)
  const open = tokensCss.indexOf('{', start)
  let depth = 0
  for (let i = open; i < tokensCss.length; i++) {
    if (tokensCss[i] === '{') depth++
    else if (tokensCss[i] === '}') {
      depth--
      if (depth === 0) return tokensCss.slice(open + 1, i)
    }
  }
  throw new Error(`unclosed block ${selector}`)
}

function token(block: string, name: string): string {
  const match = new RegExp(`--${name}\\s*:\\s*([^;]+);`).exec(block)
  if (!match) throw new Error(`missing token --${name}`)
  return match[1].trim()
}

const light = section(":root,\nhtml[data-theme='light']")
const dark = section("html[data-theme='dark']")
const shared = section(':root {')

describe('light tokens (晨光靛蓝)', () => {
  it('matches the canonical palette and radius', () => {
    expect(token(light, 'pms-bg')).toBe('#F4F5FB')
    expect(token(light, 'pms-card')).toBe('#FFFFFF')
    expect(token(light, 'pms-line')).toBe('#E8EAF3')
    expect(token(light, 'pms-text')).toBe('#0F172A')
    expect(token(light, 'pms-muted')).toBe('#64748B')
    expect(token(light, 'pms-faint')).toBe('#94A3B8')
    expect(token(light, 'pms-brand')).toBe('#4F46E5')
    expect(token(light, 'pms-brand-soft')).toBe('#EEF2FF')
    expect(token(light, 'pms-brand-ink')).toBe('#3730A3')
    expect(token(light, 'pms-ok')).toBe('#059669')
    expect(token(light, 'pms-warn')).toBe('#D97706')
    expect(token(light, 'pms-danger')).toBe('#DC2626')
    expect(token(light, 'pms-radius-card')).toBe('16px')
  })
})

describe('dark tokens (夜航墨蓝)', () => {
  it('matches the canonical palette and radius', () => {
    expect(token(dark, 'pms-bg')).toBe('#070C18')
    expect(token(dark, 'pms-panel')).toBe('#0C1424')
    expect(token(dark, 'pms-card')).toBe('#101A2E')
    expect(token(dark, 'pms-line')).toBe('#1C2942')
    expect(token(dark, 'pms-text')).toBe('#E7EDF7')
    expect(token(dark, 'pms-muted')).toBe('#8A9BB5')
    expect(token(dark, 'pms-faint')).toBe('#5A6B85')
    expect(token(dark, 'pms-accent')).toBe('#2DD4BF')
    expect(token(dark, 'pms-accent-soft')).toBe('rgba(45, 212, 191, .12)')
    expect(token(dark, 'pms-amber')).toBe('#FBBF24')
    expect(token(dark, 'pms-rose')).toBe('#FB7185')
    expect(token(dark, 'pms-indigo')).toBe('#818CF8')
    expect(token(dark, 'pms-radius-card')).toBe('18px')
  })
})

describe('Element Plus mapping and typography', () => {
  it('maps primary/background/text/border to theme tokens for both themes', () => {
    expect(token(light, 'el-color-primary')).toBe('#4F46E5')
    expect(token(dark, 'el-color-primary')).toBe('#2DD4BF')
    expect(token(light, 'el-bg-color')).toBe('#FFFFFF')
    expect(token(dark, 'el-bg-color')).toBe('#101A2E')
    expect(token(light, 'el-text-color-primary')).toBe('#0F172A')
    expect(token(dark, 'el-text-color-primary')).toBe('#E7EDF7')
    expect(token(light, 'el-border-color')).toBe('#E8EAF3')
    expect(token(dark, 'el-border-color')).toBe('#1C2942')
  })

  it('never contains the Element Plus default blue #409EFF', () => {
    expect(tokensCss.toUpperCase()).not.toContain('#409EFF')
    expect(otherCss.toUpperCase()).not.toContain('#409EFF')
  })

  it('uses the required font stack and font-size ladder', () => {
    expect(token(shared, 'pms-font-family')).toContain('PingFang SC')
    expect(token(shared, 'pms-font-family')).toContain('HarmonyOS Sans SC')
    expect(token(shared, 'pms-font-family')).toContain('Microsoft YaHei')
    expect(token(shared, 'pms-font-family')).toContain('Noto Sans SC')
    expect(token(shared, 'pms-fs-12')).toBe('12px')
    expect(token(shared, 'pms-fs-13')).toBe('13px')
    expect(token(shared, 'pms-fs-14')).toBe('14px')
    expect(token(shared, 'pms-fs-15')).toBe('15px')
    expect(token(shared, 'pms-fs-20')).toBe('20px')
    expect(token(shared, 'pms-fs-24')).toBe('24px')
    expect(token(shared, 'pms-fs-38')).toBe('38px')
    expect(token(shared, 'pms-space-1')).toBe('4px')
    expect(token(shared, 'pms-space-6')).toBe('24px')
  })
})

describe('WCAG contrast', () => {
  it('keeps body and muted text above 4.5:1', () => {
    expect(contrastRatio('#0F172A', '#F4F5FB')).toBeGreaterThanOrEqual(4.5)
    expect(contrastRatio('#0F172A', '#FFFFFF')).toBeGreaterThanOrEqual(4.5)
    expect(contrastRatio('#475569', '#F4F5FB')).toBeGreaterThanOrEqual(4.5)
    expect(contrastRatio('#64748B', '#FFFFFF')).toBeGreaterThanOrEqual(4.5)
    expect(contrastRatio('#3730A3', '#EEF2FF')).toBeGreaterThanOrEqual(4.5)
    expect(contrastRatio('#FFFFFF', '#4F46E5')).toBeGreaterThanOrEqual(4.5)
    expect(contrastRatio('#047857', '#ECFDF5')).toBeGreaterThanOrEqual(4.5)
    expect(contrastRatio('#B45309', '#FFF7ED')).toBeGreaterThanOrEqual(4.5)
    expect(contrastRatio('#B91C1C', '#FEF2F2')).toBeGreaterThanOrEqual(4.5)
    expect(contrastRatio('#E7EDF7', '#070C18')).toBeGreaterThanOrEqual(4.5)
    expect(contrastRatio('#E7EDF7', '#101A2E')).toBeGreaterThanOrEqual(4.5)
    expect(contrastRatio('#8A9BB5', '#101A2E')).toBeGreaterThanOrEqual(4.5)
    expect(contrastRatio('#99F6E4', '#101A2E')).toBeGreaterThanOrEqual(4.5)
    expect(contrastRatio('#FB7185', '#101A2E')).toBeGreaterThanOrEqual(4.5)
    expect(contrastRatio('#03131A', '#2DD4BF')).toBeGreaterThanOrEqual(4.5)
    expect(contrastRatio('#03131A', '#0EA5E9')).toBeGreaterThanOrEqual(4.5)
  })

  it('keeps danger and success button hover text above 4.5:1 in both themes', () => {
    for (const [label, block] of [
      ['light', light],
      ['dark', dark],
    ] as const) {
      const dangerInk = token(block, 'pms-danger-hover-ink')
      const dangerBg = token(block, 'pms-danger-hover')
      const okInk = token(block, 'pms-ok-hover-ink')
      const okBg = token(block, 'pms-ok-hover')
      expect(contrastRatio(dangerInk, dangerBg), `${label} danger hover`).toBeGreaterThanOrEqual(4.5)
      expect(contrastRatio(okInk, okBg), `${label} success hover`).toBeGreaterThanOrEqual(4.5)
    }
    expect(elementPlusCss).toContain('color: var(--pms-danger-hover-ink)')
    expect(elementPlusCss).toContain('background: var(--pms-danger-hover)')
    expect(elementPlusCss).toContain('color: var(--pms-ok-hover-ink)')
    expect(elementPlusCss).toContain('background: var(--pms-ok-hover)')
  })

  it('constrains the account menu dropdown to the sidebar width', () => {
    expect(mainCss).toMatch(/\.account-dropdown[^{]*\{[^}]*width:\s*100%/)
    expect(mainCss).toMatch(/\.account-trigger[^{]*\{[^}]*max-width:\s*100%/)
  })

  it('keeps control borders and focus rings above 3:1', () => {
    expect(contrastRatio('#76869E', '#FFFFFF')).toBeGreaterThanOrEqual(3)
    expect(contrastRatio('#76869E', '#F4F5FB')).toBeGreaterThanOrEqual(3)
    expect(contrastRatio('#5A7296', '#101A2E')).toBeGreaterThanOrEqual(3)
  })
})
