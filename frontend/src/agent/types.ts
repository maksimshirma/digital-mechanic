export type VerdictStatus = 'green' | 'yellow' | 'red' | 'gray'

export type Source = { document: string; page: number }

// Рисунок руководства, который агент показал в ответе
export type Figure = { id: string; caption: string; document: string; page: number }

export type TicketOffer = {
  offer: boolean
  message?: string
  warning: string | null
  checks: string[]
  draft_ready: boolean
}

export type VerdictKind = 'normal' | 'anomaly' | 'insufficient' | 'failed'

export type VerdictCode = {
  kind: VerdictKind
  status: VerdictStatus
  headline: string
  title: string | null
  // Наблюдаемые признаки из ответа ML: у «данных недостаточно», когда ML назвал неисправность
  description?: string | null
  // Процент уверенности из ответа ML; у сбоя проверки нет
  confidence: number | null
  low_confidence: boolean
  urgency: string | null
  retry_record: boolean
  subscription_limit: boolean
}

export type NormalFields = { recommendations: string[]; limitations: string[]; sources: Source[] }

export type AnomalyFields = {
  signs: string[]
  causes: string[]
  risks: string[]
  usage: string[]
  repair: string[]
  limitations: string[]
  sources: Source[]
}

export type InsufficientFields = { limitations: string[] }

// Поля агента зависят от вида вердикта; у сбоя проверки их нет
export type VerdictFields = Partial<NormalFields & AnomalyFields & InsufficientFields>

export type Verdict = {
  code: VerdictCode
  agent: VerdictFields
  ticket?: TicketOffer
}

export type TextEvent = {
  text: string
  verdict?: Verdict
  ticket?: TicketOffer
  figures?: Figure[]
  subscription_limit?: boolean
}

export type AgentEvent =
  | { event: 'status'; data: { step?: number; tool?: string } }
  | { event: 'text'; data: TextEvent }
  | { event: 'done'; data: { steps: number; limit_reached: boolean } }
  | { event: 'error'; data: { message: string } }
