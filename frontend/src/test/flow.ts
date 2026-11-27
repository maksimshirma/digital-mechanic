import { act, fireEvent, screen, waitFor } from '@testing-library/react'
import { expect, vi } from 'vitest'
import type { Vehicle } from '../api/types.ts'
import ru from '../locales/ru.json'
import { RECORDING_SECONDS } from '../mechanic/setup.ts'
import { empty, json, type Route } from './fetchMock.ts'

export const MAZ: Vehicle = {
  vehicle_id: 'M333YK47',
  garage_no: 'Г-101',
  make: 'МАЗ',
  model: 'МАЗ-5337',
  engine_model: 'ЯМЗ-236М2',
  checks_left: true,
}

export const SESSION = 'DS-000007'
export const STREAM = `/api/sessions/${SESSION}/agent/stream`

// Всё, что нужно пройти до вердикта; маршруты теста идут первыми и перекрывают эти
export function flowRoutes(extra: Route[], vehicle = MAZ): Route[] {
  return [
    ...extra,
    { path: '/api/vehicles', reply: () => json([vehicle]) },
    { path: '/api/demo', reply: () => json({ available: false, on: false }) },
    { path: '/api/library/documents', reply: () => json([{ id: 'doc-1', title: 'ЯМЗ-236М2 РЭ' }]) },
    { method: 'POST', path: '/api/sessions', reply: () => json({ session_id: SESSION, vehicle }, 201) },
    { path: /\/history\?limit=5$/, reply: () => json([]) },
    { method: 'POST', path: `/api/sessions/${SESSION}/stand-photo`, reply: () => empty(201) },
    { method: 'POST', path: `/api/sessions/${SESSION}/complete`, reply: () => empty() },
  ]
}

export function useFlowTimers() {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  URL.createObjectURL = vi.fn(() => 'blob:stand')
  URL.revokeObjectURL = vi.fn()
}

export async function seconds(count: number) {
  for (let i = 0; i < count; i++) {
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1000)
    })
  }
}

// Выбор ТС → карточка → фото стенда → запись → анализ → вердикт
export async function reachVerdict(vehicle = MAZ) {
  fireEvent.click(await screen.findByText(vehicle.vehicle_id))
  fireEvent.click(await screen.findByRole('button', { name: ru.card.start }))
  await screen.findByRole('heading', { name: ru.steps.setup })
  const input = document.querySelector('input[type=file]') as HTMLInputElement
  fireEvent.change(input, { target: { files: [new File(['x'], 'stand.jpg', { type: 'image/jpeg' })] } })
  await screen.findByRole('img', { name: ru.setup.standAlt })
  fireEvent.click(screen.getByRole('button', { name: ru.setup.confirmPhoto }))
  await waitFor(() => expect(screen.queryByRole('button', { name: ru.setup.confirmPhoto })).toBeNull())
  fireEvent.click(screen.getByRole('button', { name: ru.setup.record }))
  fireEvent.click(screen.getByRole('button', { name: ru.reminder.ready }))
  await seconds(RECORDING_SECONDS)
  fireEvent.click(screen.getByRole('button', { name: ru.setup.analyse }))
  await screen.findByRole('region', { name: ru.verdict.title })
}
