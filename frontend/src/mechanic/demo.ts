import { apiJson, apiResponse, jsonBody } from '../api/client.ts'
import type { DemoCheck, DemoState } from '../api/types.ts'

export const fetchDemo = () => apiJson<DemoState>('/demo')

export const switchDemo = (on: boolean) => apiJson<DemoState>('/demo', jsonBody({ on }, 'PUT'))

export const fetchDemoChecks = (vehicleId: string) =>
  apiJson<DemoCheck[]>(`/vehicles/${encodeURIComponent(vehicleId)}/demo-checks`)

export async function resetProgress(vehicleId: string): Promise<void> {
  const response = await apiResponse(
    `/vehicles/${encodeURIComponent(vehicleId)}/reset-progress`,
    { method: 'POST' },
  )
  if (!response.ok) throw new Error(String(response.status))
}
