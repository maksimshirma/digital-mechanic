import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import type { Vehicle } from '../api/types.ts'
import '../i18n.ts'
import ru from '../locales/ru.json'
import { calls, json, mockApi, type Route } from '../test/fetchMock.ts'
import { verdict, verdictReply } from '../test/sse.ts'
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
  await screen.findByRole('heading', { name: ru.steps.stand })
}

async function takeStandPhoto() {
  const input = document.querySelector('input[type=file]') as HTMLInputElement
  fireEvent.change(input, { target: { files: [new File(['x'], 'stand.jpg', { type: 'image/jpeg' })] } })
  await screen.findByRole('img', { name: ru.setup.standAlt })
  fireEvent.click(screen.getByRole('button', { name: ru.setup.confirmPhoto }))
  await screen.findByRole('heading', { name: ru.steps.setup })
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
  fireEvent.click(screen.getByRole('button', { name: ru.reminder.ready }))
  await seconds(RECORDING_SECONDS)
}

function button(name: string) {
  return screen.getByRole('button', { name }) as HTMLButtonElement
}

test('the stand step only takes the photo: recording is on the next step', async () => {
  mockApi(routes(() => verdictReply('green')))
  render(<MechanicApp onLogout={() => {}} />)
  await openSetup()

  expect(screen.getByText(ru.hint.standPlace)).toBeTruthy()
  expect(screen.getByText(ru.setup.takePhoto)).toBeTruthy()
  expect(screen.queryByRole('button', { name: ru.setup.record })).toBeNull()
  expect(screen.queryByRole('button', { name: ru.setup.analyse })).toBeNull()
  expect(screen.queryByRole('button', { name: ru.setup.next })).toBeNull()
})

async function shoot() {
  const input = document.querySelector('input[type=file]') as HTMLInputElement
  fireEvent.change(input, { target: { files: [new File(['x'], 'stand.jpg', { type: 'image/jpeg' })] } })
  await screen.findByRole('img', { name: ru.setup.standAlt })
}

test('stand photo is previewed first and uploaded only after confirm', async () => {
  const mock = mockApi(routes(() => verdictReply('green')))
  render(<MechanicApp onLogout={() => {}} />)
  await openSetup()

  await shoot()
  expect(calls(mock, 'POST', '/api/sessions/DS-000007/stand-photo')).toHaveLength(0)
  expect(screen.queryByRole('button', { name: ru.setup.next })).toBeNull()
  expect(button(ru.setup.retake)).toBeTruthy()

  fireEvent.click(button(ru.setup.confirmPhoto))
  await screen.findByRole('heading', { name: ru.steps.setup })
  expect(button(ru.setup.record).disabled).toBe(false)
  expect(calls(mock, 'POST', '/api/sessions/DS-000007/stand-photo')).toHaveLength(1)
})

test('stand photo can be retaken before recording and locks once recording starts', async () => {
  const mock = mockApi(routes(() => verdictReply('green')))
  render(<MechanicApp onLogout={() => {}} />)
  await openSetup()

  await takeStandPhoto()
  fireEvent.click(button(ru.shell.back))
  await screen.findByRole('heading', { name: ru.steps.stand })
  expect(screen.getByText(ru.setup.retake)).toBeTruthy()
  await shoot()
  // Новое фото снова требует подтверждения
  expect(screen.queryByRole('button', { name: ru.setup.next })).toBeNull()
  fireEvent.click(button(ru.setup.confirmPhoto))
  await screen.findByRole('heading', { name: ru.steps.setup })
  expect(calls(mock, 'POST', '/api/sessions/DS-000007/stand-photo')).toHaveLength(2)

  await record()
  fireEvent.click(button(ru.shell.back))
  await screen.findByRole('heading', { name: ru.steps.stand })
  expect(screen.queryByText(ru.setup.retake)).toBeNull()
  expect(button(ru.setup.next)).toBeTruthy()
})

test('upload failure after confirm keeps the preview with a retry', async () => {
  let fail = true
  const mock = mockApi([
    {
      method: 'POST',
      path: '/api/sessions/DS-000007/stand-photo',
      reply: () => (fail ? new Response(null, { status: 503 }) : new Response(null, { status: 201 })),
    },
    ...routes(() => verdictReply('green')),
  ])
  render(<MechanicApp onLogout={() => {}} />)
  await openSetup()
  await shoot()

  fireEvent.click(button(ru.setup.confirmPhoto))
  const retry = await screen.findByRole('button', { name: ru.common.retry })
  expect(button(ru.setup.confirmPhoto)).toBeTruthy()
  expect(screen.getByRole('heading', { name: ru.steps.stand })).toBeTruthy()

  fail = false
  fireEvent.click(retry)
  await screen.findByRole('heading', { name: ru.steps.setup })
  expect(calls(mock, 'POST', '/api/sessions/DS-000007/stand-photo')).toHaveLength(2)
})

test('recording lasts five seconds and cannot be stopped, then analysis opens the verdict', async () => {
  const mock = mockApi(routes(() => verdictReply('yellow')))
  render(<MechanicApp onLogout={() => {}} />)
  await openSetup()
  await takeStandPhoto()

  fireEvent.click(button(ru.setup.record))
  fireEvent.click(screen.getByRole('button', { name: ru.reminder.ready }))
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
      code: { ...verdict('gray').code, headline: 'Повторите запись' },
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

test('every recording start asks for the reminder first and cancel starts nothing', async () => {
  mockApi(routes(() => verdictReply('green')))
  render(<MechanicApp onLogout={() => {}} />)
  await openSetup()
  await takeStandPhoto()

  fireEvent.click(button(ru.setup.record))
  expect(screen.getByRole('dialog', { name: ru.reminder.title })).toBeTruthy()
  expect(screen.getByText(ru.reminder.text)).toBeTruthy()
  expect(screen.getByRole('img', { name: ru.reminder.diagramAlt })).toBeTruthy()
  expect(screen.queryByRole('status', { name: ru.setup.recording })).toBeNull()

  fireEvent.click(button(ru.reminder.cancel))
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  expect(screen.queryByRole('status', { name: ru.setup.recording })).toBeNull()
  expect(button(ru.setup.record)).toBeTruthy()

  fireEvent.click(button(ru.setup.record))
  fireEvent.click(button(ru.reminder.ready))
  // Диалог ещё закрывается: ждём, пока основная часть снова станет доступной
  expect(await screen.findByRole('status', { name: ru.setup.recording })).toBeTruthy()
})

test('the reminder is shown again before a repeated recording', async () => {
  const failed = () =>
    verdictReply('gray', {
      code: { ...verdict('gray').code, headline: 'Повторите запись' },
    })
  mockApi(routes(failed))
  render(<MechanicApp onLogout={() => {}} />)
  await openSetup()
  await takeStandPhoto()
  await record()
  fireEvent.click(button(ru.setup.analyse))
  fireEvent.click(await screen.findByRole('button', { name: ru.result.recordAgain }))
  await screen.findByRole('heading', { name: ru.steps.setup })

  fireEvent.click(button(ru.setup.recordAgain))
  expect(screen.getByRole('dialog', { name: ru.reminder.title })).toBeTruthy()
})
