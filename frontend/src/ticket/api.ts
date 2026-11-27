import { ApiError, apiJson, apiResponse, errorMessage } from '../api/client.ts'

export type Reference = { manual: string; pdf_page: number }

export type DraftFields = {
  vehicle_id?: string
  anomaly_type?: string | null
  conclusion?: string
  urgency?: string | null
  operations?: string[]
  spare_parts?: string[]
  references?: Reference[]
}

export type Draft = { fields: DraftFields; first_confirmed: boolean; second_confirmed: boolean }

export type SendResult =
  | { status: 'created'; ticketId: string; message: string }
  | { status: 'rejected'; reasons: { code: string; message: string }[] }
  | { status: 'toir'; message: string }

// Первое подтверждение: черновик показывается механику
export const confirmDraft = (sessionId: string) =>
  apiJson<Draft>(`/sessions/${sessionId}/draft/confirm`, { method: 'POST' })

export const fetchDraft = (sessionId: string) => apiJson<Draft>(`/sessions/${sessionId}/draft`)

// Второе подтверждение и отправка: 201 и 200 — заявка есть, 422 — хук, 502 — сбой ТОиР
export async function sendTicket(sessionId: string): Promise<SendResult> {
  const response = await apiResponse(`/sessions/${sessionId}/ticket`, { method: 'POST' })
  const body = await response.json().catch(() => ({}))
  if (response.status === 200 || response.status === 201) {
    return { status: 'created', ticketId: body.ticket_id, message: body.message }
  }
  if (response.status === 422 && Array.isArray(body.reasons)) {
    return { status: 'rejected', reasons: body.reasons }
  }
  if (response.status === 502) return { status: 'toir', message: body.message ?? '' }
  const kind = response.status >= 500 ? 'unavailable' : 'http'
  throw new ApiError(kind, response.status, body, errorMessage(body))
}
