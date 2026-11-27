import { json, type Route } from '../test/fetchMock.ts'
import type { FleetVehicle, ScorePoint, SessionSummary, Usage, VehicleCard } from './api.ts'

export const USAGE: Usage = {
  spent_usd: 0.42,
  limit_usd: 1,
  share: 0.42,
  warning: false,
  cycles: 7,
  period_start: '2026-11-27T00:00:00+03:00',
  period_end: '2026-11-28T00:00:00+03:00',
}

export const usageRoute = (usage: Usage = USAGE): Route => ({
  path: '/api/subscription/usage',
  reply: () => json(usage),
})


const base = { make: 'МАЗ', model: 'МАЗ-5337', engine_model: 'ЯМЗ-236М2' }

export const FLEET: FleetVehicle[] = [
  { ...base, vehicle_id: 'B002BB77', garage_no: 'Г-202', group: 'quarantine', urgency: 'high', last_checked_at: '2026-11-01T10:00:00+03:00', defects: 3, notify_chief: true },
  { ...base, vehicle_id: 'D004DD77', garage_no: 'Г-404', group: 'insufficient_data', urgency: null, last_checked_at: null, defects: 0, notify_chief: false },
  { ...base, vehicle_id: 'A001AA77', garage_no: 'Г-101', group: 'normal', urgency: null, last_checked_at: '2026-10-20T10:00:00+03:00', defects: 0, notify_chief: false },
]

export const point = (n: number, score: number | null): ScorePoint => ({
  session_id: `DS-00000${n}`,
  checked_at: `2026-10-0${n}T10:00:00+03:00`,
  anomaly_score: score,
})

export const card = (scores: ScorePoint[]): VehicleCard => ({
  vehicle: { vehicle_id: 'A001AA77', garage_no: 'Г-101', ...base },
  group: 'normal',
  history: [
    { kind: 'ticket', at: '2026-10-05T12:00:00+03:00', session_id: 'DS-000003', scenario: null, status: null, ticket_id: 'T-77' },
    { kind: 'check', at: '2026-10-05T10:00:00+03:00', session_id: 'DS-000003', scenario: 'S11', status: 'anomaly', ticket_id: null },
  ],
  scores,
})

export const SUMMARY: SessionSummary = {
  session_id: 'DS-000003',
  vehicle_id: 'A001AA77',
  scenario: 'S11',
  urgency: 'medium',
  verdict: { status: 'yellow', action: 'проверить насос' },
  ticket: { ticket_id: 'T-77', status: 'sent' },
  cost_usd: 0.0123,
}
