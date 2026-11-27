import { apiJson, apiResponse, jsonBody } from '../api/client.ts'
import type { HistoryEntry, Vehicle } from '../api/types.ts'

const vehiclePath = (vehicleId: string) => `/vehicles/${encodeURIComponent(vehicleId)}`

export const fetchVehicles = () => apiJson<Vehicle[]>('/vehicles')

export const createSession = (vehicleId: string) =>
  apiJson<{ session_id: string; vehicle: Vehicle }>('/sessions', jsonBody({ vehicle_id: vehicleId }))

export const fetchHistory = (vehicleId: string) =>
  apiJson<HistoryEntry[]>(`${vehiclePath(vehicleId)}/history?limit=5`)

export type PlateReply =
  | { status: 'candidate'; plate: string; vehicle: Vehicle }
  | { status: 'choose_from_list'; reason: string; plate: string | null; vehicles: Vehicle[] }

export const LIMIT_REASON = 'limit_exceeded'

export const recognizePlate = (image: string) =>
  apiJson<PlateReply>('/plate/recognize', jsonBody({ image }))

export async function uploadStandPhoto(sessionId: string, photo: Blob): Promise<void> {
  const form = new FormData()
  form.append('photo', photo, 'stand.jpg')
  await apiJson(`/sessions/${sessionId}/stand-photo`, { method: 'POST', body: form })
}

export async function completeSession(sessionId: string): Promise<void> {
  const response = await apiResponse(`/sessions/${sessionId}/complete`, { method: 'POST' })
  // 409 — сессия уже завершена: для механика итог тот же
  if (!response.ok && response.status !== 409) throw new Error(String(response.status))
}

export function vehicleTitle(vehicle: Vehicle): string {
  return [vehicle.make, vehicle.model].filter(Boolean).join(' ')
}

// Поиск в одном поле по госномеру, гаражному номеру и марке-модели, без учёта регистра
export function matchesVehicle(vehicle: Vehicle, query: string): boolean {
  const needle = query.trim().toLowerCase().replace(/\s+/g, '')
  if (!needle) return true
  const haystack = [vehicle.vehicle_id, vehicle.garage_no, vehicle.make, vehicle.model ?? '']
    .join('|')
    .toLowerCase()
    .replace(/\s+/g, '')
  return haystack.includes(needle)
}
