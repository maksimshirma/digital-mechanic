import type { Group } from './api.ts'

export const GROUP_COLOR: Record<Group, 'error' | 'warning' | 'default' | 'success'> = {
  quarantine: 'error',
  attention: 'warning',
  insufficient_data: 'default',
  normal: 'success',
}

export const formatDateTime = (iso: string) =>
  new Date(iso).toLocaleString('ru-RU', { dateStyle: 'short', timeStyle: 'short' })
