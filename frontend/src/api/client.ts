// Единый вход в API: 401 возвращает на экран входа, сбой сети и 5xx — общие состояния экрана
export type ApiErrorKind = 'network' | 'unavailable' | 'unauthorized' | 'http'

export class ApiError extends Error {
  readonly kind: ApiErrorKind
  readonly status: number | null
  readonly body: unknown

  constructor(kind: ApiErrorKind, status: number | null, body: unknown, message: string) {
    super(message)
    this.kind = kind
    this.status = status
    this.body = body
  }
}

type Listener = () => void

let onUnauthorized: Listener = () => {}
// true — запрос дошёл до сервера, false — сети нет
let onConnectivity: (online: boolean) => void = () => {}

export function setUnauthorizedHandler(listener: Listener): void {
  onUnauthorized = listener
}

export function setConnectivityHandler(listener: (online: boolean) => void): void {
  onConnectivity = listener
}

async function readBody(response: Response): Promise<unknown> {
  const text = await response.text()
  if (!text) return null
  try {
    return JSON.parse(text)
  } catch {
    return text
  }
}

export function errorMessage(body: unknown): string {
  if (body && typeof body === 'object' && 'detail' in body) {
    const detail = (body as { detail: unknown }).detail
    if (typeof detail === 'string') return detail
  }
  if (body && typeof body === 'object' && 'message' in body) {
    const message = (body as { message: unknown }).message
    if (typeof message === 'string') return message
  }
  return ''
}

// Ответ без проверки тела: для потоков SSE и ответов, где важен код (201/200/422/502)
export async function apiResponse(path: string, init: RequestInit = {}): Promise<Response> {
  let response: Response
  try {
    response = await fetch(`/api${path}`, { credentials: 'same-origin', ...init })
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    onConnectivity(false)
    throw new ApiError('network', null, null, 'network')
  }
  onConnectivity(true)
  if (response.status === 401) {
    onUnauthorized()
    throw new ApiError('unauthorized', 401, await readBody(response), 'unauthorized')
  }
  return response
}

export async function apiJson<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await apiResponse(path, init)
  const body = await readBody(response)
  if (response.ok) return body as T
  const kind: ApiErrorKind = response.status >= 500 ? 'unavailable' : 'http'
  throw new ApiError(kind, response.status, body, errorMessage(body))
}

export function jsonBody(data: unknown, method = 'POST'): RequestInit {
  return { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }
}
