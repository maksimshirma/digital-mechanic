import { apiJson } from '../api/client.ts'
import type { HistoryEntry, Vehicle } from '../api/types.ts'

export type Usage = {
  spent_usd: number
  limit_usd: number
  share: number
  warning: boolean
  cycles: number
  period_start: string
  period_end: string
}

export const fetchUsage = () => apiJson<Usage>('/subscription/usage')

// Расход подписки — центы; цена одной сессии — доли цента, поэтому знаков больше
export function formatUsd(value: number, digits = 2): string {
  return `$${value > 0 && value < 0.01 ? value.toFixed(4) : value.toFixed(digits)}`
}

export function formatPeriod(start: string, end: string): string {
  const format = (iso: string) => new Date(iso).toLocaleString('ru-RU', { dateStyle: 'short', timeStyle: 'short' })
  return `${format(start)} — ${format(end)}`
}

export type Group = 'quarantine' | 'attention' | 'insufficient_data' | 'normal'

export type FleetVehicle = Vehicle & {
  group: Group
  urgency: 'high' | 'medium' | 'low' | null
  last_checked_at: string | null
  defects: number
  notify_chief: boolean
}

export type ScorePoint = { session_id: string; checked_at: string; anomaly_score: number | null }

export type VehicleCard = {
  vehicle: Vehicle
  group: Group
  history: HistoryEntry[]
  scores: ScorePoint[]
}

export type SessionSummary = {
  session_id: string
  vehicle_id: string
  scenario: string | null
  urgency: 'high' | 'medium' | 'low' | null
  verdict: { status: 'green' | 'yellow' | 'red' | 'gray'; action: string | null } | null
  ticket: { ticket_id: string; status: string } | null
  cost_usd: number
}

export const GROUPS: Group[] = ['quarantine', 'attention', 'insufficient_data', 'normal']

export const fetchFleet = () => apiJson<FleetVehicle[]>('/chief/fleet')

export const fetchVehicleCard = (vehicleId: string) =>
  apiJson<VehicleCard>(`/chief/vehicles/${encodeURIComponent(vehicleId)}`)

export const fetchSessionSummary = (sessionId: string) =>
  apiJson<SessionSummary>(`/chief/sessions/${encodeURIComponent(sessionId)}`)
