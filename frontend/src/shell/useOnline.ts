import { useEffect, useState } from 'react'
import { setConnectivityHandler } from '../api/client.ts'

// Связь есть, пока браузер онлайн и последний запрос дошёл до сервера
export function useOnline(): boolean {
  const [browserOnline, setBrowserOnline] = useState(() => navigator.onLine)
  const [reachable, setReachable] = useState(true)

  useEffect(() => {
    const up = () => setBrowserOnline(true)
    const down = () => setBrowserOnline(false)
    window.addEventListener('online', up)
    window.addEventListener('offline', down)
    setConnectivityHandler(setReachable)
    return () => {
      window.removeEventListener('online', up)
      window.removeEventListener('offline', down)
      setConnectivityHandler(() => {})
    }
  }, [])

  return browserOnline && reachable
}
