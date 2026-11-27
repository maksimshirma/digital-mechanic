import { ApiError, apiJson, apiResponse, jsonBody } from '../api/client.ts'
import type { Role } from '../api/types.ts'

export async function fetchRole(): Promise<Role | null> {
  try {
    const body = await apiJson<{ role: Role }>('/auth/me')
    return body.role
  } catch (error) {
    if (error instanceof ApiError && error.kind === 'unauthorized') return null
    throw error
  }
}

export type LoginResult = { status: 'ok' } | { status: 'wrong' } | { status: 'locked'; retryAfter: number }

export async function login(code: string): Promise<LoginResult> {
  try {
    const response = await apiResponse('/auth/login', jsonBody({ code }))
    if (response.status === 429) {
      return { status: 'locked', retryAfter: Number(response.headers.get('Retry-After')) || 60 }
    }
    if (!response.ok) throw new ApiError('unavailable', response.status, null, '')
    return { status: 'ok' }
  } catch (error) {
    if (error instanceof ApiError && error.kind === 'unauthorized') return { status: 'wrong' }
    throw error
  }
}

export async function logout(): Promise<void> {
  await apiResponse('/auth/logout', { method: 'POST' })
}
