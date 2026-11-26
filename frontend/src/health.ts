export type HealthStatus = 'checking' | 'ok' | 'unavailable'

export const HEALTH_TIMEOUT_MS = 5000

// Запрос всегда завершается: ответом, ошибкой, таймаутом или отменой снаружи
export async function checkHealth(signal: AbortSignal): Promise<'ok' | 'unavailable'> {
  const controller = new AbortController()
  const abort = () => controller.abort()
  const timer = setTimeout(abort, HEALTH_TIMEOUT_MS)
  signal.addEventListener('abort', abort)
  try {
    const response = await fetch('/api/health', { signal: controller.signal })
    if (!response.ok) return 'unavailable'
    const body: unknown = await response.json()
    return (body as { status?: string } | null)?.status === 'ok' ? 'ok' : 'unavailable'
  } catch {
    return 'unavailable'
  } finally {
    clearTimeout(timer)
    signal.removeEventListener('abort', abort)
  }
}
