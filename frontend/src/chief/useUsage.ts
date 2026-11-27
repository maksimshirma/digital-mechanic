import { useCallback, useEffect, useState } from 'react'
import { fetchUsage, type Usage } from './api.ts'
import type { Load } from '../mechanic/useLoad.ts'

export const USAGE_POLL_MS = 60_000

// Расход подписки: загрузка при открытии и смене раздела, затем раз в минуту
export function useUsage(section: string): { state: Load<Usage>; retry: () => void } {
  const [state, setState] = useState<Load<Usage>>({ status: 'loading' })
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let current = true
    const refresh = () =>
      fetchUsage().then(
        (data) => current && setState({ status: 'ok', data }),
        (error: unknown) => current && setState({ status: 'error', error }),
      )
    void refresh()
    const timer = setInterval(() => void refresh(), USAGE_POLL_MS)
    return () => {
      current = false
      clearInterval(timer)
    }
  }, [section, attempt])

  const retry = useCallback(() => {
    setState({ status: 'loading' })
    setAttempt((value) => value + 1)
  }, [])

  return { state, retry }
}
