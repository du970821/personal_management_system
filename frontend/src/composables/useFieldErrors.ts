import { reactive } from 'vue'

export function useFieldErrors<K extends string>(fields: readonly K[]) {
  const errors = reactive({} as Record<K, string>) as Record<K, string>

  function clear() {
    for (const field of fields) errors[field] = ''
  }

  function apply(details: unknown, map?: Partial<Record<string, K>>) {
    if (!Array.isArray(details)) return
    for (const raw of details) {
      const detail = raw as { field?: string; message?: string }
      const rawField = String(detail.field || '')
      const field = (map?.[rawField] ?? rawField) as K
      if (fields.includes(field)) {
        errors[field] = String(detail.message || '字段不合法')
      }
    }
  }

  return { errors, clear, apply }
}
