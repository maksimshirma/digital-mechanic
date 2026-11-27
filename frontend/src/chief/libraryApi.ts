import { apiJson } from '../api/client.ts'
import type { Vehicle } from '../api/types.ts'

export type LibraryDocument = {
  id: string
  title: string
  engine_models: string[]
  pages: number | null
  status: 'processing' | 'ready'
  archived: boolean
  is_starter: boolean
}

export type UploadStatus = { id: string; status: 'processing' | 'ready' | 'failed'; reason: string | null }

export const POLL_MS = 3000

export const fetchDocuments = () => apiJson<LibraryDocument[]>('/library/documents')

export const fetchUpload = (id: string) => apiJson<UploadStatus>(`/library/uploads/${encodeURIComponent(id)}`)

export function uploadDocument(file: File, title: string, engineModels: string[]): Promise<{ id: string }> {
  const form = new FormData()
  form.append('file', file)
  form.append('title', title)
  for (const model of engineModels) form.append('engine_models', model)
  return apiJson('/library/documents', { method: 'POST', body: form })
}

const documentPath = (id: string) => `/library/documents/${encodeURIComponent(id)}`

export const archiveDocument = (id: string) => apiJson<null>(`${documentPath(id)}/archive`, { method: 'POST' })

export const restoreDocument = (id: string) => apiJson<null>(`${documentPath(id)}/restore`, { method: 'POST' })

// Модели двигателей парка: загрузить руководство можно только для них
export async function fetchEngineModels(): Promise<string[]> {
  const vehicles = await apiJson<Vehicle[]>('/vehicles')
  return [...new Set(vehicles.map((vehicle) => vehicle.engine_model))].sort()
}
