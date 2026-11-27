import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import type { Vehicle } from '../api/types.ts'
import '../i18n.ts'
import ru from '../locales/ru.json'
import { calls, empty, json, mockApi, type Route } from '../test/fetchMock.ts'
import { verdictReply } from '../test/sse.ts'
import { MechanicApp } from './MechanicApp.tsx'
import { RECORDING_SECONDS } from './setup.ts'

vi.mock('../photos/compress.ts', () => ({
  compressToDataUrl: vi.fn().mockResolvedValue('data:image/jpeg;base64,AAAA'),
  compressImage: vi.fn().mockResolvedValue(new Blob(['x'], { type: 'image/jpeg' })),
}))

const USED: Vehicle = {
  vehicle_id: 'M333YK47',
  garage_no: 'Г-101',
  make: 'МАЗ',
  model: 'МАЗ-5337',
  engine_model: 'ЯМЗ-236М2',
  checks_left: false,
}
const STREAM = '/api/sessions/DS-000007/agent/stream'

function routes(demoOn: boolean): Route[] {
  return [
    { path: '/api/vehicles', reply: () => json([USED]) },
    { path: '/api/demo', reply: () => json({ available: true, on: demoOn }) },
    { path: '/api/library/documents', reply: () => json([]) },
    { method: 'POST', path: '/api/sessions', reply: () => json({ session_id: 'DS-000007', vehicle: USED }, 201) },
    { path: /\/history\?limit=5$/, reply: () => json([]) },
    { method: 'POST', path: '/api/sessions/DS-000007/stand-photo', reply: () => empty(201) },
    {
      path: '/api/vehicles/M333YK47/demo-checks',
      reply: () =>
        json([
          { session_id: 'S-0001', label: 'S-0001 — норма' },
          { session_id: 'S-0005', label: 'S-0005 — F08, отклонение' },
        ]),
    },
    { method: 'POST', path: '/api/vehicles/M333YK47/reset-progress', reply: () => empty() },
    { method: 'POST', path: STREAM, reply: () => verdictReply('yellow') },
  ]
}

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  URL.createObjectURL = vi.fn(() => 'blob:stand')
  URL.revokeObjectURL = vi.fn()
})

afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

async function openCard() {
  fireEvent.click(await screen.findByText(USED.vehicle_id))
  await screen.findByRole('heading', { name: ru.steps.card })
}

async function recordInSetup() {
  fireEvent.click(screen.getByRole('button', { name: ru.card.start }))
  await screen.findByRole('heading', { name: ru.steps.setup })
  const input = document.querySelector('input[type=file]') as HTMLInputElement
  fireEvent.change(input, { target: { files: [new File(['x'], 'stand.jpg', { type: 'image/jpeg' })] } })
  await screen.findByRole('img', { name: ru.setup.standAlt })
  fireEvent.click(screen.getByRole('button', { name: ru.setup.confirmPhoto }))
  await waitFor(() => expect(screen.queryByRole('button', { name: ru.setup.confirmPhoto })).toBeNull())
  fireEvent.click(screen.getByRole('button', { name: ru.setup.record }))
  fireEvent.click(screen.getByRole('button', { name: ru.reminder.ready }))
  for (let i = 0; i < RECORDING_SECONDS; i++) {
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1000)
    })
  }
}

test('chosen recorded check goes to analysis', async () => {
  const mock = mockApi(routes(true))
  render(<MechanicApp onLogout={() => {}} />)
  await openCard()
  await recordInSetup()

  fireEvent.mouseDown(await screen.findByRole('combobox', { name: ru.demo.check }))
  fireEvent.click(within(await screen.findByRole('listbox')).getByText('S-0005 — F08, отклонение'))
  const analyse = screen.getByRole('button', { name: ru.setup.analyse }) as HTMLButtonElement
  expect(analyse.disabled).toBe(false)
  fireEvent.click(analyse)

  expect(await screen.findByRole('region', { name: ru.verdict.title })).toBeTruthy()
  const body = JSON.parse(String(calls(mock, 'POST', STREAM)[0][1]!.body))
  expect(body).toMatchObject({ kind: 'button', demo_check: 'S-0005' })
})

test('reset progress makes the recorded check available again', async () => {
  const mock = mockApi(routes(true))
  render(<MechanicApp onLogout={() => {}} />)
  await openCard()
  expect(screen.getByText(ru.card.noChecks)).toBeTruthy()

  fireEvent.click(screen.getByRole('button', { name: ru.demo.reset }))

  expect(await screen.findByText(ru.demo.resetDone)).toBeTruthy()
  expect(screen.queryByText(ru.card.noChecks)).toBeNull()
  expect(calls(mock, 'POST', '/api/vehicles/M333YK47/reset-progress')).toHaveLength(1)
  await recordInSetup()
  expect((screen.getByRole('button', { name: ru.setup.analyse }) as HTMLButtonElement).disabled).toBe(false)
})

test('without demo mode there is no picker and no reset', async () => {
  mockApi(routes(false))
  render(<MechanicApp onLogout={() => {}} />)
  await openCard()

  expect(screen.queryByRole('button', { name: ru.demo.reset })).toBeNull()
  await recordInSetup()
  expect(screen.queryByRole('combobox', { name: ru.demo.check })).toBeNull()
})
