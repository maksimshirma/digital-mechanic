import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import type { DemoState } from '../api/types.ts'
import { fetchDemo, switchDemo } from './demo.ts'

type Value = {
  // Был ли во вкладке ответ об исчерпанном лимите подписки: после него на шагах анализа видна плашка
  limitReached: boolean
  markLimit: () => void
  demo: DemoState
  setDemoOn: (on: boolean) => Promise<void>
}

const OFF: DemoState = { available: false, on: false }

const MechanicContext = createContext<Value>({
  limitReached: false,
  markLimit: () => {},
  demo: OFF,
  setDemoOn: async () => {},
})

export function MechanicProvider({ children }: { children: ReactNode }) {
  const [limitReached, setLimitReached] = useState(false)
  const [demo, setDemo] = useState<DemoState>(OFF)

  useEffect(() => {
    // Без ответа о демо-режиме переключатель просто не показывается
    fetchDemo().then(setDemo, () => setDemo(OFF))
  }, [])

  const markLimit = useCallback(() => setLimitReached(true), [])
  const setDemoOn = useCallback(async (on: boolean) => setDemo(await switchDemo(on)), [])

  const value = useMemo(
    () => ({ limitReached, markLimit, demo, setDemoOn }),
    [limitReached, markLimit, demo, setDemoOn],
  )
  return <MechanicContext.Provider value={value}>{children}</MechanicContext.Provider>
}

// eslint-disable-next-line react-refresh/only-export-components
export function useMechanic(): Value {
  return useContext(MechanicContext)
}
