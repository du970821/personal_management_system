import { afterEach, describe, expect, it, vi } from 'vitest'
import { copyText } from '@/utils/clipboard'

function setSecureContext(value: boolean) {
  Object.defineProperty(window, 'isSecureContext', { value, configurable: true })
}

function setClipboard(clipboard: unknown) {
  Object.defineProperty(navigator, 'clipboard', { value: clipboard, configurable: true })
}

describe('copyText', () => {
  afterEach(() => {
    vi.restoreAllMocks()
    localStorage.clear()
    sessionStorage.clear()
  })

  it('uses navigator.clipboard in a secure context', async () => {
    setSecureContext(true)
    const writeText = vi.fn().mockResolvedValue(undefined)
    setClipboard({ writeText })
    const execCommand = vi.fn()
    Object.defineProperty(document, 'execCommand', { value: execCommand, configurable: true })
    const ok = await copyText('secret-value')
    expect(ok).toBe(true)
    expect(writeText).toHaveBeenCalledWith('secret-value')
    expect(execCommand).not.toHaveBeenCalled()
  })

  it('falls back to a temporary textarea and execCommand on HTTP origins', async () => {
    setSecureContext(false)
    setClipboard(undefined)
    const execCommand = vi.fn().mockReturnValue(true)
    Object.defineProperty(document, 'execCommand', { value: execCommand, configurable: true })
    const ok = await copyText('secret-value')
    expect(ok).toBe(true)
    expect(execCommand).toHaveBeenCalledWith('copy')
    expect(document.querySelectorAll('textarea').length).toBe(0)
  })

  it('clears temporary value and restores focus when the clipboard API is rejected', async () => {
    setSecureContext(true)
    const writeText = vi.fn().mockRejectedValue(new Error('denied'))
    setClipboard({ writeText })
    const execCommand = vi.fn().mockReturnValue(true)
    Object.defineProperty(document, 'execCommand', { value: execCommand, configurable: true })
    const button = document.createElement('button')
    document.body.appendChild(button)
    button.focus()
    const ok = await copyText('secret-value')
    expect(ok).toBe(true)
    expect(execCommand).toHaveBeenCalledWith('copy')
    expect(document.querySelectorAll('textarea').length).toBe(0)
    expect(document.activeElement).toBe(button)
    button.remove()
  })

  it('returns false when the fallback also fails and never leaks to storage or console', async () => {
    setSecureContext(false)
    setClipboard(undefined)
    Object.defineProperty(document, 'execCommand', { value: vi.fn().mockReturnValue(false), configurable: true })
    const log = vi.spyOn(console, 'log').mockImplementation(() => {})
    const ok = await copyText('secret-value')
    expect(ok).toBe(false)
    expect(log).not.toHaveBeenCalled()
    expect(JSON.stringify(localStorage)).not.toContain('secret-value')
    expect(JSON.stringify(sessionStorage)).not.toContain('secret-value')
    expect(document.querySelectorAll('textarea').length).toBe(0)
  })
})
