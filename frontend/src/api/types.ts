export type Role = 'mechanic' | 'chief'

export type Vehicle = {
  vehicle_id: string
  garage_no: string
  make: string
  model: string | null
  engine_model: string
  checks_left?: boolean
}

export type HistoryEntry = {
  kind: 'check' | 'ticket'
  at: string
  session_id: string
  scenario: string | null
  status: string | null
  ticket_id: string | null
}

export type DemoState = { available: boolean; on: boolean }

export type DemoCheck = { session_id: string; label: string }
