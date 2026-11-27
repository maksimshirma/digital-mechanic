import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import type { Vehicle } from '../api/types.ts'
import '../i18n.ts'
import ru from '../locales/ru.json'
import { calls, json, mockApi, type Route } from '../test/fetchMock.ts'
import { verdictReply } from '../test/sse.ts'
import { MechanicApp } from './MechanicApp.tsx'
import { RECORDING_SECONDS } from './setup.ts'

vi.mock('../photos/compress.ts', () => ({
  compressToDataUrl: vi.fn().mockResolvedValue('data:image/jpeg;base64,AAAA'),
  compressImage: vi.fn().mockResolvedValue(new Blob(['x'], { type: 'image/jpeg' })),
}))

const MAZ: Vehicle = {
  vehicle_id: 'M333YK47',
  garage_no: 'Г-101',
  make: 'МАЗ',
  model: 'МАЗ-5337',
  engine_model: 'ЯМЗ-236М2',
  checks_left: true,
}

const STREAM = '/api/sessions/DS-000007/agent/stream'

function routes(stream: Route['reply'], vehicle = MAZ): Route[] {
  return [
    { path: '/api/vehicles', reply: () => json([vehicle]) },
    { path: '/api/demo', reply: () => json({ available: false, on: false }) },
    { path: '/api/library/documents', reply: () => json([]) },
    { method: 'POST', path: '/api/sessions', reply: () => json({ session_id: 'DS-000007', vehicle }, 201) },
    { path: /\/history\?limit=5$/, reply: () => json([]) },
    { method: 'POST', path: '/api/sessions/DS-000007/stand-photo', reply: () => new Response(null, { status: 201 }) },
    { method: 'POST', path: STREAM, reply: stream },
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

async function openSetup(vehicle = MAZ) {
  fireEvent.click(await screen.findByText(vehicle.vehicle_id))
  fireEvent.click(await screen.findByRole('button', { name: ru.card.start }))
  await screen.findByRole('heading', { name: ru.steps.setup })
}

async function takeStandPhoto() {
  const input = document.querySelector('input[type=file]') as HTMLInputElement
  fireEvent.change(input, { target: { files: [new File(['x'], 'stand.jpg', { type: 'image/jpeg' })] } })
  await screen.findByRole('img', { name: ru.setup.standAlt })
}

// Таймер записи тикает раз в секунду, каждый тик — после рендера
async function seconds(count: number) {
  for (let i = 0; i < count; i++) {
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1000)
    })
  }
}

async function record(name = ru.setup.record) {
  fireEvent.click(screen.getByRole('button', { name }))
  await seconds(RECORDING_SECONDS)
}

function button(name: string) {
  return screen.getByRole('button', { name }) as HTMLButtonElement
}

test('without a stand photo recording is not available', async () => {
  mockApi(routes(() => verdictReply('green')))
  render(<MechanicApp onLogout={() => {}} />)
  await openSetup()

  expect(button(ru.setup.record).disabled).toBe(true)
  expect(button(ru.setup.analyse).disabled).toBe(true)
})

test('stand photo is uploaded, can be retaken, and locks once recording starts', async () => {
  const mock = mockApi(routes(() => verdictReply('green')))
  render(<MechanicApp onLogout={() => {}} />)
  await openSetup()

  await takeStandPhoto()
  expect(screen.getByText(ru.setup.retake)).toBeTruthy()
  await takeStandPhoto()
  expect(calls(mock, 'POST', '/api/sessions/DS-000007/stand-photo')).toHaveLength(2)

  fireEvent.click(button(ru.setup.record))
  expect(screen.queryByText(ru.setup.retake)).toBeNull()
  expect(screen.getByRole('status', { name: ru.setup.recording })).toBeTruthy()
})

test('recording lasts five seconds and cannot be stopped, then analysis opens the verdict', async () => {
  const mock = mockApi(routes(() => verdictReply('yellow')))
  render(<MechanicApp onLogout={() => {}} />)
  await openSetup()
  await takeStandPhoto()

  fireEvent.click(button(ru.setup.record))
  await seconds(RECORDING_SECONDS - 1)
  expect(button(ru.setup.analyse).disabled).toBe(true)
  expect(screen.queryByRole('button', { name: ru.setup.record })).toBeNull()
  await seconds(1)
  fireEvent.click(button(ru.setup.analyse))

  expect(await screen.findByRole('region', { name: ru.verdict.title })).toBeTruthy()
  const body = JSON.parse(String(calls(mock, 'POST', STREAM)[0][1]!.body))
  expect(body).toMatchObject({ kind: 'button' })
  expect(body.demo_check).toBeUndefined()
})

test('check_failed shows no diagnosis and records again in the same session', async () => {
  const failed = () =>
    verdictReply('gray', {
      code: { status: 'gray', action: 'Повторите запись', urgency: null, retry_record: true, subscription_limit: false },
    })
  const mock = mockApi(routes(failed))
  render(<MechanicApp onLogout={() => {}} />)
  await openSetup()
  await takeStandPhoto()
  await record()
  fireEvent.click(button(ru.setup.analyse))

  expect(await screen.findByText('Повторите запись')).toBeTruthy()
  fireEvent.click(await screen.findByRole('button', { name: ru.result.recordAgain }))

  await screen.findByRole('heading', { name: ru.steps.setup })
  expect(button(ru.setup.analyse).disabled).toBe(true)
  expect(screen.queryByText(ru.setup.retake)).toBeNull()
  await record(ru.setup.recordAgain)
  fireEvent.click(button(ru.setup.analyse))
  await screen.findByText('Повторите запись')
  expect(calls(mock, 'POST', '/api/sessions')).toHaveLength(1)
  expect(calls(mock, 'POST', STREAM)).toHaveLength(2)
})

test('no recorded checks left keeps analysis disabled', async () => {
  mockApi(routes(() => verdictReply('green'), { ...MAZ, checks_left: false }))
  render(<MechanicApp onLogout={() => {}} />)
  await openSetup()
  await takeStandPhoto()
  await record()

  expect(button(ru.setup.analyse).disabled).toBe(true)
  expect(screen.getByText(ru.card.noChecks)).toBeTruthy()
})
