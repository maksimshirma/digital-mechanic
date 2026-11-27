import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import type { Vehicle } from '../api/types.ts'
import '../i18n.ts'
import ru from '../locales/ru.json'
import { calls, json, mockApi, type Route } from '../test/fetchMock.ts'
import { MechanicApp } from './MechanicApp.tsx'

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
const KAMAZ: Vehicle = {
  vehicle_id: 'A001AA77',
  garage_no: 'Г-202',
  make: 'КАМАЗ',
  model: 'КАМАЗ-5490',
  engine_model: 'КАМАЗ-740',
  checks_left: false,
}

function base(extra: Route[] = []): Route[] {
  return [
    ...extra,
    { path: '/api/vehicles', reply: () => json([MAZ, KAMAZ]) },
    { path: '/api/demo', reply: () => json({ available: false, on: false }) },
    {
      method: 'POST',
      path: '/api/sessions',
      reply: (init) => {
        const id = JSON.parse(String(init.body)).vehicle_id
        return json({ session_id: 'DS-000007', vehicle: id === MAZ.vehicle_id ? MAZ : KAMAZ }, 201)
      },
    },
    {
      path: /\/api\/vehicles\/.+\/history\?limit=5$/,
      reply: () =>
        json([
          { kind: 'ticket', at: '2026-11-20T10:00:00Z', session_id: 'DS-000003', scenario: null, status: null, ticket_id: 'T-42' },
          { kind: 'check', at: '2026-11-19T10:00:00Z', session_id: 'DS-000003', scenario: 'S11', status: 'anomaly', ticket_id: null },
        ]),
    },
  ]
}

beforeEach(() => {
  vi.unstubAllGlobals()
})

afterEach(cleanup)

function photo() {
  const input = document.querySelector('input[type=file]') as HTMLInputElement
  fireEvent.change(input, { target: { files: [new File(['x'], 'plate.jpg', { type: 'image/jpeg' })] } })
}

test('search filters by plate, garage number and make without case', async () => {
  mockApi(base())
  render(<MechanicApp onLogout={() => {}} />)
  await screen.findByText(MAZ.vehicle_id)
  const search = screen.getByLabelText(ru.vehicle.search)

  fireEvent.change(search, { target: { value: 'г-202' } })
  expect(screen.queryByText(MAZ.vehicle_id)).toBeNull()
  expect(screen.getByText(KAMAZ.vehicle_id)).toBeTruthy()

  fireEvent.change(search, { target: { value: 'маз-5337' } })
  expect(screen.getByText(MAZ.vehicle_id)).toBeTruthy()
  expect(screen.queryByText(KAMAZ.vehicle_id)).toBeNull()

  fireEvent.change(search, { target: { value: 'm333' } })
  expect(screen.getByText(MAZ.vehicle_id)).toBeTruthy()
})

test('choosing from the list creates a session and opens the card with history', async () => {
  const mock = mockApi(base())
  render(<MechanicApp onLogout={() => {}} />)

  fireEvent.click(await screen.findByText(MAZ.vehicle_id))

  expect(await screen.findByRole('heading', { name: ru.steps.card })).toBeTruthy()
  expect(await screen.findByText('Заявка T-42')).toBeTruthy()
  expect(screen.getByText('Отклонение · S11')).toBeTruthy()
  expect(calls(mock, 'POST', '/api/sessions')).toHaveLength(1)
  expect(screen.queryByText(ru.card.noChecks)).toBeNull()
})

test('vehicle without recorded checks shows that they ran out', async () => {
  mockApi(base())
  render(<MechanicApp onLogout={() => {}} />)

  fireEvent.click(await screen.findByText(KAMAZ.vehicle_id))

  expect(await screen.findByText(ru.card.noChecks)).toBeTruthy()
})

test('plate photo gives a candidate to confirm', async () => {
  const mock = mockApi(
    base([
      {
        method: 'POST',
        path: '/api/plate/recognize',
        reply: () => json({ status: 'candidate', plate: MAZ.vehicle_id, vehicle: MAZ }),
      },
    ]),
  )
  render(<MechanicApp onLogout={() => {}} />)
  await screen.findByText(MAZ.vehicle_id)

  photo()
  expect(await screen.findByText(`Это ${MAZ.vehicle_id}, МАЗ МАЗ-5337?`)).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: ru.vehicle.confirmYes }))

  expect(await screen.findByRole('heading', { name: ru.steps.card })).toBeTruthy()
  const body = JSON.parse(String(calls(mock, 'POST', '/api/plate/recognize')[0][1]!.body))
  expect(body.image).toMatch(/^data:image\/jpeg/)
})

test('rejected candidate leaves the list', async () => {
  mockApi(
    base([
      {
        method: 'POST',
        path: '/api/plate/recognize',
        reply: () => json({ status: 'candidate', plate: MAZ.vehicle_id, vehicle: MAZ }),
      },
    ]),
  )
  render(<MechanicApp onLogout={() => {}} />)
  await screen.findByText(MAZ.vehicle_id)

  photo()
  fireEvent.click(await screen.findByRole('button', { name: ru.vehicle.confirmNo }))

  expect(await screen.findByText(ru.vehicle.chooseFromList)).toBeTruthy()
  expect(await screen.findByRole('heading', { name: ru.steps.vehicle })).toBeTruthy()
})

test('unread plate falls back to the list', async () => {
  mockApi(
    base([
      {
        method: 'POST',
        path: '/api/plate/recognize',
        reply: () => json({ status: 'choose_from_list', reason: 'unread', plate: null, vehicles: [MAZ, KAMAZ] }),
      },
    ]),
  )
  render(<MechanicApp onLogout={() => {}} />)
  await screen.findByText(MAZ.vehicle_id)

  photo()

  expect(await screen.findByText(ru.vehicle.plateUnread)).toBeTruthy()
  expect(screen.getByText(KAMAZ.vehicle_id)).toBeTruthy()
})

test('exhausted limit shows the reason and the list stays', async () => {
  mockApi(
    base([
      {
        method: 'POST',
        path: '/api/plate/recognize',
        reply: () =>
          json({ status: 'choose_from_list', reason: 'limit_exceeded', plate: null, vehicles: [MAZ] }),
      },
    ]),
  )
  render(<MechanicApp onLogout={() => {}} />)
  await screen.findByText(MAZ.vehicle_id)

  photo()

  expect(await screen.findByText(ru.limit.banner)).toBeTruthy()
  await waitFor(() => expect(screen.getByText(MAZ.vehicle_id)).toBeTruthy())
})

test('unavailable recognition shows an error, the list still works', async () => {
  mockApi(base([{ method: 'POST', path: '/api/plate/recognize', reply: () => json({ detail: 'LLM' }, 503) }]))
  render(<MechanicApp onLogout={() => {}} />)
  await screen.findByText(MAZ.vehicle_id)

  photo()

  expect(await screen.findByText(ru.common.unavailable)).toBeTruthy()
  fireEvent.click(screen.getByText(MAZ.vehicle_id))
  expect(await screen.findByRole('heading', { name: ru.steps.card })).toBeTruthy()
})
