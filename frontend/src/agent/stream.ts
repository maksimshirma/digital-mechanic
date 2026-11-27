import { ApiError, apiResponse, errorMessage, jsonBody } from '../api/client.ts'
import type { AgentEvent } from './types.ts'

// Один блок SSE: «event: <имя>\ndata: <json>»
export function parseEvent(chunk: string): AgentEvent | null {
  let event = ''
  const data: string[] = []
  for (const line of chunk.split('\n')) {
    if (line.startsWith('event:')) event = line.slice(6).trim()
    else if (line.startsWith('data:')) data.push(line.slice(5).trim())
  }
  if (!event || data.length === 0) return null
  try {
    return { event, data: JSON.parse(data.join('\n')) } as AgentEvent
  } catch {
    return null
  }
}

// POST с ответом SSE: события приходят по мере работы агента; код не 200 — ApiError
export async function streamAgent(
  path: string,
  body: unknown,
  onEvent: (event: AgentEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const response = await apiResponse(path, { ...jsonBody(body), signal })
  if (!response.ok) {
    const text = await response.text()
    let parsed: unknown = text
    try {
      parsed = JSON.parse(text)
    } catch {
      // тело не JSON — текст как есть
    }
    const kind = response.status >= 500 ? 'unavailable' : 'http'
    throw new ApiError(kind, response.status, parsed, errorMessage(parsed))
  }
  if (!response.body) return
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, '\n')
    let split = buffer.indexOf('\n\n')
    while (split >= 0) {
      const event = parseEvent(buffer.slice(0, split))
      if (event) onEvent(event)
      buffer = buffer.slice(split + 2)
      split = buffer.indexOf('\n\n')
    }
  }
  const tail = parseEvent(buffer.trim())
  if (tail) onEvent(tail)
}
