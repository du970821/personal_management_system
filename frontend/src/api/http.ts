let csrfToken = ''

export function setCsrfToken(token: string) {
  csrfToken = token
}

export class ApiError extends Error {
  status: number
  code: string
  requestId: string
  details: unknown
  retryAfter?: number

  constructor(status: number, code: string, message: string, requestId = '', details: unknown = null) {
    super(message)
    this.status = status
    this.code = code
    this.requestId = requestId
    this.details = details
  }
}

let unauthorizedHandler: (() => void) | null = null
let stepUpHandler: (() => Promise<boolean>) | null = null

export function setUnauthorizedHandler(fn: () => void) {
  unauthorizedHandler = fn
}

export function setStepUpHandler(fn: () => Promise<boolean>) {
  stepUpHandler = fn
}

export interface RequestOptions {
  method?: string
  body?: unknown
}

function buildHeaders(method: string, hasBody: boolean, extra?: HeadersInit): Headers {
  const headers = new Headers(extra)
  headers.set('Accept', 'application/json')
  if (hasBody) headers.set('Content-Type', 'application/json')
  if (csrfToken && !['GET', 'HEAD', 'OPTIONS'].includes(method.toUpperCase())) {
    headers.set('X-CSRF-Token', csrfToken)
  }
  return headers
}

async function parseError(res: Response): Promise<ApiError> {
  let body: any = null
  try {
    body = await res.json()
  } catch {
    body = null
  }
  const err = body && body.error ? body.error : {}
  const apiError = new ApiError(
    res.status,
    err.code || 'HTTP_ERROR',
    err.message || `请求失败 (${res.status})`,
    err.request_id || res.headers.get('X-Request-ID') || '',
    err.details ?? null,
  )
  const retry = res.headers.get('Retry-After')
  if (retry) apiError.retryAfter = Number(retry) || undefined
  return apiError
}

export async function api<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const method = (options.method || 'GET').toUpperCase()
  let attemptedStepUp = false
  for (;;) {
    const hasBody = options.body !== undefined
    const res = await fetch(`/api/v1${path}`, {
      method,
      headers: buildHeaders(method, hasBody),
      body: hasBody ? JSON.stringify(options.body) : undefined,
      credentials: 'same-origin',
    })
    if (res.ok) {
      if (res.status === 204) return undefined as T
      const contentType = res.headers.get('content-type') || ''
      if (contentType.includes('application/json')) return (await res.json()) as T
      return (await res.text()) as unknown as T
    }
    const error = await parseError(res)
    if (res.status === 401 && !path.startsWith('/auth/login') && !path.startsWith('/auth/totp/verify')) {
      unauthorizedHandler?.()
    }
    if (error.code === 'STEP_UP_REQUIRED' && !attemptedStepUp && stepUpHandler) {
      attemptedStepUp = true
      const ok = await stepUpHandler()
      if (ok) continue
    }
    throw error
  }
}

export async function downloadFile(path: string, body: unknown): Promise<string> {
  const res = await fetch(`/api/v1${path}`, {
    method: 'POST',
    headers: buildHeaders('POST', true),
    body: JSON.stringify(body),
    credentials: 'same-origin',
  })
  if (!res.ok) {
    throw await parseError(res)
  }
  const blob = await res.blob()
  const disposition = res.headers.get('Content-Disposition') || ''
  const match = /filename="?([^";]+)"?/.exec(disposition)
  const filename = match ? match[1] : 'export.json'
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
  return filename
}

export function queryString(params: Record<string, unknown>): string {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === '') continue
    search.set(key, String(value))
  }
  const text = search.toString()
  return text ? `?${text}` : ''
}

export function errorMessage(err: unknown): string {
  if (err instanceof ApiError) {
    const suffix = err.requestId ? ` (请求 ID: ${err.requestId})` : ''
    if (err.status === 429 && err.retryAfter) {
      return `${err.message}，请等待 ${err.retryAfter} 秒${suffix}`
    }
    return `${err.message}${suffix}`
  }
  if (err instanceof Error) return err.message
  return '操作失败'
}
