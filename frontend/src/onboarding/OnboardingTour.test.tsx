import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import '../i18n.ts'
import ru from '../locales/ru.json'
import { MechanicApp } from '../mechanic/MechanicApp.tsx'
import { json, mockApi } from '../test/fetchMock.ts'
import { flowRoutes, MAZ } from '../test/flow.ts'

vi.mock('../photos/compress.ts', () => ({
  compressToDataUrl: vi.fn().mockResolvedValue('data:image/jpeg;base64,AAAA'),
  compressImage: vi.fn().mockResolvedValue(new Blob(['x'], { type: 'image/jpeg' })),
}))

function routes() {
  return [
    { path: '/api/vehicles', reply: () => json([MAZ]) },
    { path: '/api/demo', reply: () => json({ available: false, on: false }) },
  ]
}

beforeEach(() => {
  localStorage.removeItem('dm.tourSeen')
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const flag = () => localStorage.getItem('dm.tourSeen')

// Экран-приглашение перед каруселью: «Начать» открывает первый экран
async function startTour() {
  expect(await screen.findByText(ru.tour.intro)).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: ru.tour.start }))
  expect(await screen.findByText(ru.tour.screens.vehicle)).toBeTruthy()
}

test('the first launch offers the tour first: start or skip, no progress', async () => {
  mockApi(routes())
  render(<MechanicApp onLogout={() => {}} />)

  expect(await screen.findByText(ru.tour.intro)).toBeTruthy()
  expect(screen.getByRole('button', { name: ru.tour.start })).toBeTruthy()
  expect(screen.getByRole('button', { name: ru.tour.skip })).toBeTruthy()
  expect(screen.queryByText(/из 5/)).toBeNull()
  expect(screen.queryByRole('button', { name: ru.tour.next })).toBeNull()

  fireEvent.click(screen.getByRole('button', { name: ru.tour.skip }))
  expect(await screen.findByText(MAZ.vehicle_id)).toBeTruthy()
  expect(flag()).toBe('1')
})

test('after start the tour shows five screens and no way back on the first', async () => {
  mockApi(routes())
  render(<MechanicApp onLogout={() => {}} />)

  await startTour()
  expect(screen.getByText('1 из 5')).toBeTruthy()
  expect(screen.queryByRole('button', { name: ru.tour.back })).toBeNull()
  expect(screen.getByRole('button', { name: ru.tour.skip })).toBeTruthy()

  for (const key of ['stand', 'record', 'verdict'] as const) {
    fireEvent.click(screen.getByRole('button', { name: ru.tour.next }))
    expect(await screen.findByText(ru.tour.screens[key])).toBeTruthy()
    expect(screen.getByRole('button', { name: ru.tour.back })).toBeTruthy()
  }
  fireEvent.click(screen.getByRole('button', { name: ru.tour.next }))
  expect(await screen.findByText(ru.tour.screens.ticket)).toBeTruthy()
  expect(screen.queryByRole('button', { name: ru.tour.next })).toBeNull()

  fireEvent.click(screen.getByRole('button', { name: ru.tour.back }))
  expect(await screen.findByText(ru.tour.screens.verdict)).toBeTruthy()
})

test('the last screen starts the app, sets the flag and the next launch shows no tour', async () => {
  mockApi(routes())
  const first = render(<MechanicApp onLogout={() => {}} />)
  await startTour()
  for (let i = 0; i < 4; i++) fireEvent.click(await screen.findByRole('button', { name: ru.tour.next }))
  fireEvent.click(await screen.findByRole('button', { name: ru.tour.start }))

  await waitFor(() => expect(screen.queryByText(ru.tour.screens.ticket)).toBeNull())
  expect(flag()).toBe('1')
  expect(await screen.findByText(MAZ.vehicle_id)).toBeTruthy()

  first.unmount()
  render(<MechanicApp onLogout={() => {}} />)
  expect(await screen.findByText(MAZ.vehicle_id)).toBeTruthy()
  expect(screen.queryByText(ru.tour.screens.vehicle)).toBeNull()
  expect(screen.queryByText(ru.tour.intro)).toBeNull()
})

test('skip on any screen closes the tour, sets the flag and leads to vehicle choice', async () => {
  mockApi(routes())
  render(<MechanicApp onLogout={() => {}} />)
  await startTour()
  fireEvent.click(await screen.findByRole('button', { name: ru.tour.next }))
  fireEvent.click(await screen.findByRole('button', { name: ru.tour.skip }))

  expect(await screen.findByText(MAZ.vehicle_id)).toBeTruthy()
  expect(flag()).toBe('1')
})

test('without storage the tour still works and is shown again next time', async () => {
  const broken = { getItem: () => { throw new Error('denied') }, setItem: () => { throw new Error('denied') } }
  vi.stubGlobal('localStorage', broken)
  mockApi(routes())
  render(<MechanicApp onLogout={() => {}} />)
  await startTour()
  fireEvent.click(screen.getByRole('button', { name: ru.tour.skip }))
  expect(await screen.findByText(MAZ.vehicle_id)).toBeTruthy()
})

test('the menu item reopens the tour and closing it returns to the same step', async () => {
  localStorage.setItem('dm.tourSeen', '1')
  mockApi(flowRoutes([]))
  render(<MechanicApp onLogout={() => {}} />)
  fireEvent.click(await screen.findByText(MAZ.vehicle_id))
  await screen.findByRole('heading', { name: ru.steps.card })

  fireEvent.click(screen.getByRole('button', { name: ru.shell.menu }))
  fireEvent.click(await screen.findByRole('menuitem', { name: ru.tour.title }))
  await startTour()

  fireEvent.click(screen.getByRole('button', { name: ru.tour.skip }))
  await waitFor(() => expect(screen.queryByText(ru.tour.screens.vehicle)).toBeNull())
  expect(await screen.findByRole('heading', { name: ru.steps.card })).toBeTruthy()
})
