import type { Verdict } from '../agent/types.ts'

export function sse(...events: [string, unknown][]): Response {
  const body = events.map(([event, data]) => `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`).join('')
  return new Response(body, { status: 200, headers: { 'Content-Type': 'text/event-stream' } })
}

const KINDS: Record<Verdict['code']['status'], Verdict['code']['kind']> = {
  green: 'normal',
  yellow: 'anomaly',
  red: 'anomaly',
  gray: 'failed',
}

const FIELDS: Record<Verdict['code']['kind'], Verdict['agent']> = {
  normal: { recommendations: ['Эксплуатация разрешена'], limitations: ['данных недостаточно'], sources: [] },
  anomaly: {
    signs: ['Жёсткая работа'],
    causes: ['Топливоподача'],
    risks: ['Износ'],
    usage: ['Ехать можно'],
    repair: ['Проверить форсунки'],
    limitations: ['данных недостаточно'],
    sources: [{ document: 'ЯМЗ-236М2 РЭ', page: 12 }],
  },
  insufficient: { limitations: ['Причину определить нельзя'] },
  failed: {},
}

const HEADLINES: Record<Verdict['code']['kind'], string> = {
  normal: 'Значимых отклонений не обнаружено.',
  anomaly: 'Выявлено отклонение в работе двигателя: Форсунки.',
  insufficient: 'Данных недостаточно для вывода.',
  failed: 'Проверка не удалась, заключение не формируется. Повторите запись.',
}

export function verdict(status: Verdict['code']['status'], changes: Partial<Verdict> = {}): Verdict {
  const kind = changes.code?.kind ?? KINDS[status]
  return {
    code: {
      kind,
      status,
      headline: HEADLINES[kind],
      title: kind === 'anomaly' ? 'Форсунки' : null,
      confidence: kind === 'failed' ? null : 73,
      low_confidence: false,
      urgency: kind === 'anomaly' ? 'medium' : null,
      retry_record: kind === 'failed',
      subscription_limit: false,
      ...changes.code,
    },
    agent: changes.agent ?? FIELDS[kind],
    ...(changes.ticket ? { ticket: changes.ticket } : {}),
  }
}

export function verdictReply(status: Verdict['code']['status'], extra: Partial<Verdict> = {}): Response {
  const v = verdict(status, extra)
  return sse(
    ['status', { step: 1 }],
    ['status', { tool: 'run_diagnostics' }],
    ['text', { text: JSON.stringify(v.agent), verdict: v }],
    ['done', { steps: 2, limit_reached: false }],
  )
}
