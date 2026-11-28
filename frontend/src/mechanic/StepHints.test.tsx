import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import '../i18n.ts'
import ru from '../locales/ru.json'
import { json, mockApi } from '../test/fetchMock.ts'
import { flowRoutes, MAZ, reachVerdict, seconds, SESSION, STREAM, useFlowTimers } from '../test/flow.ts'
import { sse, verdict, verdictReply } from '../test/sse.ts'
import { MechanicApp } from './MechanicApp.tsx'
import { RECORDING_SECONDS } from './setup.ts'

vi.mock('../photos/compress.ts', () => ({
  compressToDataUrl: vi.fn().mockResolvedValue('data:image/jpeg;base64,AAAA'),
  compressImage: vi.fn().mockResolvedValue(new Blob(['x'], { type: 'image/jpeg' })),
}))

beforeEach(useFlowTimers)

afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

// Главные кнопки шага: contained вне открытых диалогов
function mains() {
  return Array.from(document.querySelectorAll('.MuiButton-contained')).filter((el) => !el.closest('[role=dialog]'))
}

function expectStep(hint: string, main: string) {
  expect(screen.getByRole('note').textContent).toBe(hint)
  const found = mains()
  expect(found).toHaveLength(1)
  expect(found[0].textContent).toBe(main)
}

async function photo() {
  const input = document.querySelector('input[type=file]') as HTMLInputElement
  fireEvent.change(input, { target: { files: [new File(['x'], 'stand.jpg', { type: 'image/jpeg' })] } })
  await screen.findByRole('img', { name: ru.setup.standAlt })
}

test('every step shows one hint and exactly one main button', async () => {
  mockApi(flowRoutes([{ method: 'POST', path: STREAM, reply: () => verdictReply('green') }]))
  render(<MechanicApp onLogout={() => {}} />)

  await screen.findByText(MAZ.vehicle_id)
  expectStep(ru.hint.vehicle, ru.vehicle.platePhoto)

  fireEvent.click(screen.getByText(MAZ.vehicle_id))
  fireEvent.click(await screen.findByRole('button', { name: ru.card.start }))
  await screen.findByRole('heading', { name: ru.steps.stand })
  expectStep(ru.hint.setupNoPhoto, ru.setup.takePhoto)
  expect(screen.getByText(ru.hint.standPlace)).toBeTruthy()

  await photo()
  expectStep(ru.hint.setupPreview, ru.setup.confirmPhoto)

  fireEvent.click(screen.getByRole('button', { name: ru.setup.confirmPhoto }))
  await screen.findByRole('heading', { name: ru.steps.setup })
  expectStep(ru.hint.setupReady, ru.setup.record)

  // Назад к фото стенда: фото подтверждено, главная кнопка — «Далее»
  fireEvent.click(screen.getByRole('button', { name: ru.shell.back }))
  await screen.findByRole('heading', { name: ru.steps.stand })
  expectStep(ru.hint.standDone, ru.setup.next)
  fireEvent.click(screen.getByRole('button', { name: ru.setup.next }))
  await screen.findByRole('heading', { name: ru.steps.setup })

  fireEvent.click(screen.getByRole('button', { name: ru.setup.record }))
  fireEvent.click(screen.getByRole('button', { name: ru.reminder.ready }))
  await seconds(RECORDING_SECONDS)
  await waitFor(() => expect(screen.getByRole('note').textContent).toBe(ru.hint.setupRecorded))
  expectStep(ru.hint.setupRecorded, ru.setup.analyse)
})

test('card step shows its hint and the start button', async () => {
  mockApi(flowRoutes([]))
  render(<MechanicApp onLogout={() => {}} />)
  fireEvent.click(await screen.findByText(MAZ.vehicle_id))
  await screen.findByRole('button', { name: ru.card.start })
  expectStep(ru.hint.card, ru.card.start)
})

test('a verdict without a ticket offer has the finish button as the main one', async () => {
  mockApi(flowRoutes([{ method: 'POST', path: STREAM, reply: () => verdictReply('green') }]))
  render(<MechanicApp onLogout={() => {}} />)
  await reachVerdict()
  expectStep(ru.hint.result, ru.verdict.finish)
})

test('check_failed makes record again the main button', async () => {
  const failed = () =>
    verdictReply('gray', {
      code: { ...verdict('gray').code, headline: 'Повторите запись' },
    })
  mockApi(flowRoutes([{ method: 'POST', path: STREAM, reply: failed }]))
  render(<MechanicApp onLogout={() => {}} />)
  await reachVerdict()
  await screen.findByRole('button', { name: ru.result.recordAgain })
  expectStep(ru.hint.result, ru.result.recordAgain)
})

test('an offered ticket makes the first confirmation the main button, then the draft has one', async () => {
  const offer = { offer: true, message: 'Нужна заявка', warning: null, checks: [], draft_ready: true }
  const draft = {
    fields: { vehicle_id: 'M333YK47', anomaly_type: 'F08', conclusion: 'Вывод', urgency: 'medium', operations: [], spare_parts: [], references: [] },
    first_confirmed: true,
    second_confirmed: false,
  }
  mockApi(
    flowRoutes([
      { method: 'POST', path: STREAM, reply: () => sse(['text', { text: '{}', verdict: { ...verdict('yellow'), ticket: offer } }], ['done', { steps: 3, limit_reached: false }]) },
      { method: 'POST', path: `/api/sessions/${SESSION}/draft/confirm`, reply: () => json(draft) },
      { path: `/api/sessions/${SESSION}/draft`, reply: () => json(draft) },
    ]),
  )
  render(<MechanicApp onLogout={() => {}} />)
  await reachVerdict()
  await screen.findByRole('button', { name: ru.ticket.confirmFirst })
  expectStep(ru.hint.result, ru.ticket.confirmFirst)

  fireEvent.click(screen.getByRole('button', { name: ru.ticket.confirmFirst }))
  await screen.findByRole('heading', { name: ru.steps.draft })
  await screen.findByRole('button', { name: ru.ticket.confirmSecond })
  expectStep(ru.hint.draft, ru.ticket.confirmSecond)
})
