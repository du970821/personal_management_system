export interface Rgb {
  r: number
  g: number
  b: number
}

export function parseHexColor(value: string): Rgb | null {
  if (typeof value !== 'string') return null
  const input = value.trim()
  const rgbMatch = /^rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)/i.exec(input)
  if (rgbMatch) {
    return {
      r: Number(rgbMatch[1]),
      g: Number(rgbMatch[2]),
      b: Number(rgbMatch[3]),
    }
  }
  let hex = input
  if (!hex.startsWith('#')) return null
  hex = hex.slice(1)
  if (hex.length === 3) {
    hex = hex.split('').map((c) => c + c).join('')
  }
  if (!/^[0-9a-fA-F]{6}$/.test(hex)) return null
  return {
    r: parseInt(hex.slice(0, 2), 16),
    g: parseInt(hex.slice(2, 4), 16),
    b: parseInt(hex.slice(4, 6), 16),
  }
}

function channel(value: number): number {
  const v = value / 255
  return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4)
}

export function relativeLuminance(rgb: Rgb): number {
  return 0.2126 * channel(rgb.r) + 0.7152 * channel(rgb.g) + 0.0722 * channel(rgb.b)
}

export function luminanceFromHex(hex: string): number {
  const rgb = parseHexColor(hex)
  return rgb ? relativeLuminance(rgb) : 0
}

export function contrastRatio(foreground: string, background: string): number {
  const fg = parseHexColor(foreground)
  const bg = parseHexColor(background)
  if (!fg || !bg) return 0
  const l1 = relativeLuminance(fg)
  const l2 = relativeLuminance(bg)
  const lighter = Math.max(l1, l2)
  const darker = Math.min(l1, l2)
  return (lighter + 0.05) / (darker + 0.05)
}

/**
 * Pick a readable text color (>= 4.5:1 where possible) for a given background.
 * Falls back to light text for invalid colors.
 */
export function readableTextColor(background: string): string {
  if (!parseHexColor(background)) return '#FFFFFF'
  const light = '#FFFFFF'
  const dark = '#0F172A'
  const lightContrast = contrastRatio(light, background)
  const darkContrast = contrastRatio(dark, background)
  return darkContrast >= lightContrast ? dark : light
}

export function hashIndex(value: string, size: number): number {
  if (size <= 0) return 0
  let hash = 0
  const text = String(value || '')
  for (let i = 0; i < text.length; i++) {
    hash = (hash * 31 + text.charCodeAt(i)) >>> 0
  }
  return hash % size
}
