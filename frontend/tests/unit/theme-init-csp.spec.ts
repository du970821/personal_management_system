import { describe, expect, it, vi } from 'vitest'
import { createHash } from 'node:crypto'
import { existsSync, readFileSync } from 'node:fs'
import process from 'node:process'

const root = `${process.cwd()}/`
const indexHtml = readFileSync(`${root}index.html`, 'utf8')
const nginxConf = readFileSync(`${root}nginx/nginx.conf`, 'utf8')

function extractThemeScript(html: string): string {
  const match = /<script id="pms-theme-init">([\s\S]*?)<\/script>/.exec(html)
  if (!match) throw new Error('missing inline theme script')
  return match[1]
}

function sha256(text: string): string {
  return createHash('sha256').update(text, 'utf8').digest('base64')
}

function runInitScript(options: { saved?: string | null; systemDark?: boolean; throws?: boolean }) {
  const script = extractThemeScript(indexHtml)
  const attrs: Record<string, string> = {}
  const root = {
    style: {} as Record<string, string>,
    setAttribute(key: string, value: string) {
      attrs[key] = value
    },
    getAttribute(key: string) {
      return attrs[key]
    },
  }
  const meta = { setAttribute: vi.fn() }
  const doc = {
    documentElement: root,
    querySelector: () => meta,
  }
  const storage = {
    getItem: vi.fn(() => {
      if (options.throws) throw new Error('storage disabled')
      return options.saved ?? null
    }),
    setItem: vi.fn(),
  }
  const win = {
    matchMedia: () => ({ matches: !!options.systemDark }),
  }
  const runner = new Function('window', 'document', 'localStorage', script)
  runner(win, doc, storage)
  return { root, meta, storage }
}

describe('head theme init script', () => {
  it('follows system light/dark when no preference is stored', () => {
    const light = runInitScript({ saved: null, systemDark: false })
    expect(light.root.getAttribute('data-theme')).toBe('light')
    expect(light.root.style.colorScheme).toBe('light')
    expect(light.root.style.backgroundColor).toBe('#F4F5FB')
    expect(light.storage.setItem).not.toHaveBeenCalled()

    const dark = runInitScript({ saved: null, systemDark: true })
    expect(dark.root.getAttribute('data-theme')).toBe('dark')
    expect(dark.root.style.colorScheme).toBe('dark')
    expect(dark.root.style.backgroundColor).toBe('#070C18')
  })

  it('lets stored light/dark override system and treats system/invalid as system', () => {
    expect(runInitScript({ saved: 'dark', systemDark: false }).root.getAttribute('data-theme')).toBe('dark')
    expect(runInitScript({ saved: 'light', systemDark: true }).root.getAttribute('data-theme')).toBe('light')
    expect(runInitScript({ saved: 'system', systemDark: true }).root.getAttribute('data-theme')).toBe('dark')
    expect(runInitScript({ saved: 'nonsense', systemDark: false }).root.getAttribute('data-theme')).toBe('light')
  })

  it('falls back safely when localStorage or matchMedia throws', () => {
    const result = runInitScript({ throws: true, systemDark: true })
    expect(result.root.getAttribute('data-theme')).toBe('dark')
    const light = runInitScript({ throws: true, systemDark: false })
    expect(light.root.getAttribute('data-theme')).toBe('light')
    expect(light.root.style.backgroundColor).toBe('#F4F5FB')
  })

  it('matches the CSP sha256 hash and never allows unsafe-inline scripts', () => {
    const text = extractThemeScript(indexHtml)
    const hash = `'sha256-${sha256(text)}'`
    const cspLine = nginxConf.split('\n').find((line) => line.includes('Content-Security-Policy'))
    expect(cspLine).toBeTruthy()
    const scriptSrc = /script-src([^;]+)/.exec(cspLine || '')?.[1] || ''
    expect(scriptSrc).toContain(hash)
    expect(scriptSrc).not.toContain("'unsafe-inline'")
    expect(scriptSrc).toContain("'self'")
    expect(scriptSrc).not.toMatch(/https?:\/\//)

    const distPath = `${root}dist/index.html`
    if (existsSync(distPath)) {
      const distText = extractThemeScript(readFileSync(distPath, 'utf8'))
      expect(distText).toBe(text)
      expect(scriptSrc).toContain(`'sha256-${sha256(distText)}'`)
    }
  })
})
