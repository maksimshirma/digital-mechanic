import { useCallback, useRef, useState } from 'react'
import { ApiError } from '../api/client.ts'
import { streamAgent } from './stream.ts'
import type { TextEvent, TicketOffer, Verdict } from './types.ts'

export const LIMIT_SCENARIO = 'S44'

export type ChatMessage = {
  id: number
  role: 'user' | 'assistant'
  text: string
  images?: string[]
  verdict?: Verdict
  ticket?: TicketOffer
  scenario?: string
}

export type AgentRequest =
  | { kind: 'button'; demoCheck?: string }
  | { kind: 'chat'; text: string; images?: string[] }

type HistoryItem = { role: 'user' | 'assistant'; content: string }

type Pending = { path: string; body: unknown; history: HistoryItem[] }

export type AgentError = { error: unknown; message: string | null }

type Options = { sessionId: string; onLimit: () => void }

// Разговор с агентом во вкладке: история уходит в каждый запрос, «Повторить» шлёт тот же
export function useAgent({ sessionId, onLimit }: Options) {
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [running, setRunning] = useState(false)
  const [status, setStatus] = useState<{ step?: number; tool?: string } | null>(null)
  const [failure, setFailure] = useState<AgentError | null>(null)
  const nextId = useRef(1)
  const pending = useRef<Pending | null>(null)
  const messagesRef = useRef<ChatMessage[]>([])

  const push = useCallback((message: Omit<ChatMessage, 'id'>) => {
    const full = { ...message, id: nextId.current++ }
    messagesRef.current = [...messagesRef.current, full]
    setMessages(messagesRef.current)
    return full
  }, [])

  const run = useCallback(
    async (request: Pending): Promise<TextEvent | null> => {
      pending.current = request
      setRunning(true)
      setFailure(null)
      setStatus(null)
      let answer: TextEvent | null = null
      try {
        await streamAgent(request.path, { ...(request.body as object), history: request.history }, (event) => {
          if (event.event === 'status') setStatus(event.data)
          if (event.event === 'text') answer = event.data
          if (event.event === 'error') setFailure({ error: null, message: event.data.message })
        })
      } catch (error) {
        const message = error instanceof ApiError && error.kind === 'http' ? error.message || null : null
        setFailure({ error, message })
      } finally {
        setRunning(false)
        setStatus(null)
      }
      if (answer === null) return null
      const text = answer as TextEvent
      const scenario = text.scenario ?? text.verdict?.code.scenario
      if (scenario === LIMIT_SCENARIO) onLimit()
      push({
        role: 'assistant',
        text: text.text,
        verdict: text.verdict,
        ticket: text.ticket ?? text.verdict?.ticket,
        scenario,
      })
      pending.current = null
      return text
    },
    [onLimit, push],
  )

  const history = useCallback(
    (): HistoryItem[] =>
      messagesRef.current
        .filter((message) => message.text)
        .map((message) => ({ role: message.role, content: message.text })),
    [],
  )

  const send = useCallback(
    (request: AgentRequest) => {
      const before = history()
      const path = `/sessions/${sessionId}/agent/stream`
      if (request.kind === 'button') {
        const body = request.demoCheck ? { kind: 'button', demo_check: request.demoCheck } : { kind: 'button' }
        return run({ path, body, history: before })
      }
      push({ role: 'user', text: request.text, images: request.images })
      return run({
        path,
        body: { kind: 'chat', text: request.text, images: request.images ?? [] },
        history: before,
      })
    },
    [history, push, run, sessionId],
  )

  // Пересборка черновика: тот же поток SSE, тело запроса не нужно
  const rebuild = useCallback(
    () => run({ path: `/sessions/${sessionId}/draft/rebuild`, body: {}, history: [] }),
    [run, sessionId],
  )

  const retry = useCallback(() => {
    if (pending.current) return run(pending.current)
    return Promise.resolve(null)
  }, [run])

  return { messages, running, status, failure, send, rebuild, retry }
}

export type Agent = ReturnType<typeof useAgent>
