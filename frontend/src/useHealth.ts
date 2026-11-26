import { useCallback, useEffect, useRef, useState } from 'react'
import { checkHealth, type HealthStatus } from './health.ts'

export function useHealth(): { status: HealthStatus; retry: () => void } {
  const [status, setStatus] = useState<HealthStatus>('checking')
  const controllerRef = useRef<AbortController | null>(null)

  // Новый запрос отменяет предыдущий; результат отменённого игнорируется
  const start = useCallback(() => {
    controllerRef.current?.abort()
    const controller = new AbortController()
    controllerRef.current = controller
    void checkHealth(controller.signal).then((result) => {
      if (!controller.signal.aborted) setStatus(result)
    })
  }, [])

  useEffect(() => {
    start()
    return () => controllerRef.current?.abort()
  }, [start])

  const retry = useCallback(() => {
    setStatus('checking')
    start()
  }, [start])

  return { status, retry }
}
