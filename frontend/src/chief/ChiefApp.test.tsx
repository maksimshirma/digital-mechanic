import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import '../i18n.ts'
import ru from '../locales/ru.json'
import { calls, json, mockApi } from '../test/fetchMock.ts'
import { USAGE_POLL_MS } from './useUsage.ts'
import { ChiefApp } from './ChiefApp.tsx'
import { USAGE, usageRoute } from './fixtures.ts'

afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

const fleetRoute = { path: '/api/chief/fleet', reply: () => json([]) }
const PLATE = 'Израсходовано $0.42 из $1.00 за период'

test('the three sections are tabs and the usage plate is on every one', async () => {
  mockApi([usageRoute(), fleetRoute])

  render(<ChiefApp onLogout={() => {}} />)

  for (const name of [ru.chief.sections.fleet, ru.chief.sections.library, ru.chief.sections.usage]) {
    fireEvent.click(await screen.findByRole('tab', { name }))
    expect((await screen.findAllByText(PLATE)).length).toBeGreaterThan(0)
  }
})

test('the usage section shows period, spent, limit and cycles', async () => {
  mockApi([usageRoute(), fleetRoute])

  render(<ChiefApp onLogout={() => {}} />)
  fireEvent.click(await screen.findByRole('tab', { name: ru.chief.sections.usage }))

  expect(await screen.findByText(ru.usage.cycles)).toBeTruthy()
  expect(screen.getByText('7')).toBeTruthy()
  expect(screen.getByText(ru.usage.period)).toBeTruthy()
  expect(screen.getAllByText('$1.00').length).toBeGreaterThan(0)
})

test('a warning share shows the warning on the plate', async () => {
  mockApi([usageRoute({ ...USAGE, spent_usd: 0.85, share: 0.85, warning: true }), fleetRoute])

  render(<ChiefApp onLogout={() => {}} />)

  expect(await screen.findByText(/85%/)).toBeTruthy()
})

test('an exhausted limit says so', async () => {
  mockApi([usageRoute({ ...USAGE, spent_usd: 1.2, share: 1.2, warning: true }), fleetRoute])

  render(<ChiefApp onLogout={() => {}} />)

  expect(await screen.findByText(ru.usage.exceeded)).toBeTruthy()
})

test('usage is reloaded on section change and every minute', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const mock = mockApi([usageRoute(), fleetRoute])

  render(<ChiefApp onLogout={() => {}} />)
  await screen.findByText(PLATE)
  expect(calls(mock, 'GET', '/api/subscription/usage')).toHaveLength(1)

  fireEvent.click(screen.getByRole('tab', { name: ru.chief.sections.library }))
  await screen.findByText(PLATE)
  expect(calls(mock, 'GET', '/api/subscription/usage')).toHaveLength(2)

  await act(async () => {
    await vi.advanceTimersByTimeAsync(USAGE_POLL_MS)
  })
  expect(calls(mock, 'GET', '/api/subscription/usage')).toHaveLength(3)
})

test('a failed usage load shows an error with retry', async () => {
  let fail = true
  mockApi([
    {
      path: '/api/subscription/usage',
      reply: () => (fail ? json({ detail: 'x' }, 503) : json(USAGE)),
    },
    fleetRoute,
  ])

  render(<ChiefApp onLogout={() => {}} />)
  const retry = await screen.findByRole('button', { name: ru.common.retry })
  fail = false
  fireEvent.click(retry)

  expect(await screen.findByText(PLATE)).toBeTruthy()
})

test('the chief mechanic gets no onboarding tour', async () => {
  localStorage.removeItem('dm.tourSeen')
  mockApi([usageRoute(), fleetRoute])

  render(<ChiefApp onLogout={() => {}} />)

  expect(await screen.findByRole('tab', { name: ru.chief.sections.fleet })).toBeTruthy()
  expect(screen.queryByText(ru.tour.screens.vehicle)).toBeNull()
})
