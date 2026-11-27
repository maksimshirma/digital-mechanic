export type VerdictStatus = 'green' | 'yellow' | 'red' | 'gray'

export type Source = { document: string; page: number }

export type TicketOffer = {
  offer: boolean
  message?: string
  warning: string | null
  checks: string[]
  draft_ready: boolean
}

export type Verdict = {
  code: { status: VerdictStatus; action: string; urgency: string | null; retry_record: boolean; subscription_limit: boolean }
  agent: {
    observations: string[]
    hypotheses: string[]
    checks: string[]
    repair: string[]
    sources: Source[]
    limitations: string[]
  }
  ticket?: TicketOffer
}

export type TextEvent = {
  text: string
  verdict?: Verdict
  ticket?: TicketOffer
  subscription_limit?: boolean
}

export type AgentEvent =
  | { event: 'status'; data: { step?: number; tool?: string } }
  | { event: 'text'; data: TextEvent }
  | { event: 'done'; data: { steps: number; limit_reached: boolean } }
  | { event: 'error'; data: { message: string } }
