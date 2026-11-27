import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import type { TicketOffer } from '../agent/types.ts'
import '../i18n.ts'
import ru from '../locales/ru.json'
import { MechanicApp } from '../mechanic/MechanicApp.tsx'
import { calls, json, mockApi, type Route } from '../test/fetchMock.ts'
import { reachVerdict, SESSION, STREAM, flowRoutes, useFlowTimers } from '../test/flow.ts'
import { sse, verdict } from '../test/sse.ts'

vi.mock('../photos/compress.ts', () => ({
  compressToDataUrl: vi.fn().mockResolvedValue('data:image/jpeg;base64,AAAA'),
  compressImage: vi.fn().mockResolvedValue(new Blob(['x'], { type: 'image/jpeg' })),
}))

const OFFER: TicketOffer = { offer: true, message: 'Нужен ремонт: рекомендую оформить заявку на дефектовку.', warning: null, checks: [], draft_ready: true }
const DRAFT = {
  fields: {
    vehicle_id: 'M333YK47',
    anomaly_type: 'F08',
    conclusion: 'Жёсткая работа двигателя, требуется проверка форсунок',
    urgency: 'medium',
    operations: ['Проверить форсунки', 'Проверить давление впрыска'],
    spare_parts: [],
    references: [{ manual: 'ЯМЗ-236М2 РЭ', pdf_page: 12 }],
  },
  first_confirmed: true,
  second_confirmed: false,
}
const TICKET = `/api/sessions/${SESSION}/ticket`
const CONFIRM = `/api/sessions/${SESSION}/draft/confirm`

function withOffer(ticket = OFFER) {
  const v = { ...verdict('yellow'), ticket }
  return sse(['text', { text: '{}', verdict: v }], ['done', { steps: 3, limit_reached: false }])
}

function routes(send: Route['reply'][], ticket = OFFER, extra: Route[] = []) {
  let n = 0
  return flowRoutes([
    ...extra,
    { method: 'POST', path: STREAM, reply: () => withOffer(ticket) },
    { method: 'POST', path: CONFIRM, reply: () => json(DRAFT) },
    { path: `/api/sessions/${SESSION}/draft`, reply: () => json(DRAFT) },
    { method: 'POST', path: TICKET, reply: (init, url) => send[Math.min(n++, send.length - 1)](init, url) },
  ])
}

beforeEach(useFlowTimers)

afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

async function openDraft() {
  await reachVerdict()
  fireEvent.click(await screen.findByRole('button', { name: ru.ticket.confirmFirst }))
  await screen.findByRole('heading', { name: ru.steps.draft })
}

const created = () => json({ ticket_id: 'TOIR-77', message: 'Заявка создана, TOIR-77.' }, 201)

test('the draft shows vehicle, diagnosis, urgency, works, parts and links', async () => {
  mockApi(routes([created]))
  render(<MechanicApp onLogout={() => {}} />)

  await openDraft()

  expect(await screen.findByText('M333YK47 · МАЗ МАЗ-5337')).toBeTruthy()
  expect(screen.getByText('F08 — Жёсткая работа двигателя, требуется проверка форсунок')).toBeTruthy()
  expect(screen.getByText('средняя')).toBeTruthy()
  expect(screen.getByText('Проверить давление впрыска')).toBeTruthy()
  expect(screen.getByText(ru.ticket.noParts)).toBeTruthy()
  const link = screen.getByRole('link', { name: /ЯМЗ-236М2 РЭ, стр\. 12/ })
  expect(link.getAttribute('href')).toBe('/api/documents/doc-1/file#page=12')
  expect(screen.queryByRole('textbox')).toBeNull()
})

test('the ticket goes only after two confirmations and returns to vehicle choice', async () => {
  const mock = mockApi(routes([created]))
  render(<MechanicApp onLogout={() => {}} />)

  await reachVerdict()
  expect(calls(mock, 'POST', CONFIRM)).toHaveLength(0)
  fireEvent.click(await screen.findByRole('button', { name: ru.ticket.confirmFirst }))
  await screen.findByRole('heading', { name: ru.steps.draft })
  expect(calls(mock, 'POST', CONFIRM)).toHaveLength(1)
  expect(calls(mock, 'POST', TICKET)).toHaveLength(0)

  fireEvent.click(await screen.findByRole('button', { name: ru.ticket.confirmSecond }))

  expect(await screen.findByText('Заявка создана, TOIR-77.')).toBeTruthy()
  expect(screen.getByRole('heading', { name: ru.steps.vehicle })).toBeTruthy()
  expect(calls(mock, 'POST', TICKET)).toHaveLength(1)
})

test('an already created ticket (200) shows the same ticket_id', async () => {
  mockApi(routes([() => json({ ticket_id: 'TOIR-77', message: 'Заявка создана, TOIR-77.' }, 200)]))
  render(<MechanicApp onLogout={() => {}} />)
  await openDraft()

  fireEvent.click(await screen.findByRole('button', { name: ru.ticket.confirmSecond }))

  expect(await screen.findByText('Заявка создана, TOIR-77.')).toBeTruthy()
})

test('hook rejection lists the reasons with a hint, sending stays', async () => {
  const reasons = [{ code: 'reference_not_found', message: 'Ссылки заявки не из найденного в руководстве двигателя этого ТС.' }]
  mockApi(routes([() => json({ reasons }, 422)]))
  render(<MechanicApp onLogout={() => {}} />)
  await openDraft()

  fireEvent.click(await screen.findByRole('button', { name: ru.ticket.confirmSecond }))

  expect(await screen.findByText(reasons[0].message)).toBeTruthy()
  expect(screen.getByText(ru.ticket.fixInChat)).toBeTruthy()
  expect((screen.getByRole('button', { name: ru.ticket.confirmSecond }) as HTMLButtonElement).disabled).toBe(false)
})

test('stopped TOiR keeps the draft and the retry gives ticket_id', async () => {
  const down = () =>
    json({ scenario: 'S43', kind: 'unavailable', message: 'ТОиР недоступен, черновик сохранён, повторите отправку.' }, 502)
  const mock = mockApi(routes([down, created]))
  render(<MechanicApp onLogout={() => {}} />)
  await openDraft()

  fireEvent.click(await screen.findByRole('button', { name: ru.ticket.confirmSecond }))
  expect(await screen.findByText(ru.ticket.draftSaved)).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: ru.ticket.retrySend }))

  expect(await screen.findByText('Заявка создана, TOIR-77.')).toBeTruthy()
  expect(calls(mock, 'POST', TICKET)).toHaveLength(2)
})

test('a draft that is not ready is rebuilt before confirming', async () => {
  const mock = mockApi(
    routes([created], { ...OFFER, draft_ready: false }, [
      {
        method: 'POST',
        path: `/api/sessions/${SESSION}/draft/rebuild`,
        reply: () => sse(['text', { text: 'Черновик готов', ticket: OFFER }], ['done', { steps: 2, limit_reached: false }]),
      },
    ]),
  )
  render(<MechanicApp onLogout={() => {}} />)
  await reachVerdict()

  expect(screen.getByText(ru.ticket.notReady)).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: ru.ticket.rebuild }))

  fireEvent.click(await screen.findByRole('button', { name: ru.ticket.confirmFirst }))
  await screen.findByRole('heading', { name: ru.steps.draft })
  expect(calls(mock, 'POST', `/api/sessions/${SESSION}/draft/rebuild`)).toHaveLength(1)
})

test('a verdict without an offer has no ticket button', async () => {
  mockApi(routes([created], { offer: false, warning: null, checks: [], draft_ready: false }))
  render(<MechanicApp onLogout={() => {}} />)
  await reachVerdict()

  expect(screen.queryByRole('button', { name: ru.ticket.confirmFirst })).toBeNull()
  expect(screen.queryByRole('button', { name: ru.ticket.rebuild })).toBeNull()
})
