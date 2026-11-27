import type { Verdict } from '../agent/types.ts'

export function sse(...events: [string, unknown][]): Response {
  const body = events.map(([event, data]) => `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`).join('')
  return new Response(body, { status: 200, headers: { 'Content-Type': 'text/event-stream' } })
}

export function verdict(status: Verdict['code']['status'], changes: Partial<Verdict['agent']> = {}): Verdict {
  return {
    code: { status, action: `Действие ${status}`, urgency: status === 'yellow' ? 'medium' : null, retry_record: false, subscription_limit: false },
    agent: {
      observations: ['Наблюдение'],
      hypotheses: ['Гипотеза'],
      checks: ['Проверить форсунки'],
      repair: ['Заменить'],
      sources: [{ document: 'ЯМЗ-236М2 РЭ', page: 12 }],
      limitations: [],
      ...changes,
    },
  }
}

export function verdictReply(status: Verdict['code']['status'], extra: Partial<Verdict> = {}): Response {
  const v = { ...verdict(status), ...extra }
  return sse(
    ['status', { step: 1 }],
    ['status', { tool: 'run_diagnostics' }],
    ['text', { text: JSON.stringify(v.agent), verdict: v }],
    ['done', { steps: 2, limit_reached: false }],
  )
}
