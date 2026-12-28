export interface HighlightPart {
  text: string
  match: boolean
}

export function highlightParts(text: string, keyword: string): HighlightPart[] {
  const source = text ?? ''
  const needle = (keyword || '').trim()
  if (!needle) return [{ text: source, match: false }]
  const lowerSource = source.toLowerCase()
  const lowerNeedle = needle.toLowerCase()
  const parts: HighlightPart[] = []
  let cursor = 0
  let index = lowerSource.indexOf(lowerNeedle)
  while (index !== -1) {
    if (index > cursor) parts.push({ text: source.slice(cursor, index), match: false })
    parts.push({ text: source.slice(index, index + needle.length), match: true })
    cursor = index + needle.length
    index = lowerSource.indexOf(lowerNeedle, cursor)
  }
  if (cursor < source.length) parts.push({ text: source.slice(cursor), match: false })
  return parts.length ? parts : [{ text: source, match: false }]
}
