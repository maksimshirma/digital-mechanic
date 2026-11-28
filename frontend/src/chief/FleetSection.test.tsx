import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import '../i18n.ts'
import ru from '../locales/ru.json'
import { json, mockApi, type Route } from '../test/fetchMock.ts'
import { card, FLEET, point, SUMMARY } from './fixtures.ts'
import { FleetSection } from './FleetSection.tsx'

beforeEach(() => {
  // Recharts меряет контейнер через ResizeObserver, которого в jsdom нет
  vi.stubGlobal(
    'ResizeObserver',
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  )
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const fleetRoute: Route = { path: '/api/chief/fleet', reply: () => json(FLEET) }
const vehicleRoute = (scores: ReturnType<typeof point>[]): Route => ({
  path: '/api/chief/vehicles/A001AA77',
  reply: () => json(card(scores)),
})
const sessionRoutes: Route[] = [
  { path: '/api/chief/sessions/DS-000003', reply: () => json(SUMMARY) },
  { path: '/api/sessions/DS-000003/journal', reply: () => json([]) },
]

test('the fleet shows the group counts and the priority list in the api order', async () => {
  mockApi([fleetRoute])

  render(<FleetSection />)

  const items = await screen.findAllByRole('button', { name: /77 ·/ })
  expect(items.map((item) => item.textContent?.slice(0, 8))).toEqual(['B002BB77', 'D004DD77', 'A001AA77'])
  expect(within(screen.getByTestId('group-quarantine')).getByText('1')).toBeTruthy()
  expect(within(screen.getByTestId('group-attention')).getByText('0')).toBeTruthy()
  expect(within(screen.getByTestId('group-insufficient_data')).getByText(ru.chief.groups.insufficient_data)).toBeTruthy()
  expect(within(screen.getByTestId('group-normal')).getByText('1')).toBeTruthy()
})

test('a group card filters the list to its vehicles and back returns the whole fleet', async () => {
  mockApi([fleetRoute, vehicleRoute([point(1, 0.2)])])
  render(<FleetSection />)
  await screen.findAllByRole('button', { name: /77 ·/ })

  fireEvent.click(within(screen.getByTestId('group-quarantine')).getByRole('button'))
  const group = ru.chief.groups.quarantine
  expect(await screen.findByRole('heading', { name: `ТС в группе «${group}»` })).toBeTruthy()
  expect(screen.getAllByRole('button', { name: /77 ·/ }).map((item) => item.textContent?.slice(0, 8))).toEqual(['B002BB77'])

  fireEvent.click(within(screen.getByTestId('group-attention')).getByRole('button'))
  expect(await screen.findByText(ru.chief.fleet.emptyGroup)).toBeTruthy()
  expect(screen.queryAllByRole('button', { name: /77 ·/ })).toHaveLength(0)

  fireEvent.click(screen.getByRole('button', { name: ru.shell.back }))
  expect(await screen.findByRole('heading', { name: ru.chief.fleet.priority })).toBeTruthy()
  expect(screen.getAllByRole('button', { name: /77 ·/ })).toHaveLength(3)
})

test('back from a vehicle opened in a group returns to the same filtered list', async () => {
  mockApi([fleetRoute, vehicleRoute([point(1, 0.2)])])
  render(<FleetSection />)
  fireEvent.click(within(await screen.findByTestId('group-normal')).getByRole('button'))
  fireEvent.click(await screen.findByRole('button', { name: /A001AA77/ }))
  await screen.findByTestId('score-chart')

  fireEvent.click(screen.getByRole('button', { name: ru.shell.back }))

  const group = ru.chief.groups.normal
  expect(await screen.findByRole('heading', { name: `ТС в группе «${group}»` })).toBeTruthy()
  expect(screen.getAllByRole('button', { name: /77 ·/ })).toHaveLength(1)
})

test('a failed fleet load shows an error with retry', async () => {
  let fail = true
  mockApi([{ path: '/api/chief/fleet', reply: () => (fail ? json({ detail: 'x' }, 503) : json(FLEET)) }])

  render(<FleetSection />)
  const retry = await screen.findByRole('button', { name: ru.common.retry })
  fail = false
  fireEvent.click(retry)

  expect(await screen.findByText(/B002BB77/)).toBeTruthy()
})

test('a vehicle card shows history and a chart with a trend from three points', async () => {
  mockApi([fleetRoute, vehicleRoute([point(1, 0.2), point(2, 0.4), point(3, 0.6)])])

  render(<FleetSection />)
  fireEvent.click(await screen.findByRole('button', { name: /A001AA77/ }))

  const chart = await screen.findByTestId('score-chart')
  expect(chart.getAttribute('data-line')).toBe('true')
  expect(chart.getAttribute('aria-label')).toContain('0.20, 0.40, 0.60')
  expect(screen.getByText(ru.chief.trend.rising)).toBeTruthy()
  expect(screen.getByText(/T-77/)).toBeTruthy()
  expect(screen.queryByText(/S11/)).toBeNull()
})

test('under three points there is no trend line and the card says so', async () => {
  mockApi([fleetRoute, vehicleRoute([point(1, 0.2), point(2, 0.4)])])

  render(<FleetSection />)
  fireEvent.click(await screen.findByRole('button', { name: /A001AA77/ }))

  const chart = await screen.findByTestId('score-chart')
  expect(chart.getAttribute('data-line')).toBe('false')
  expect(screen.getByText(ru.chief.trend.insufficient)).toBeTruthy()
})

test('a history entry opens the session card with verdict, ticket, cost and the journal', async () => {
  mockApi([fleetRoute, vehicleRoute([point(1, 0.2)]), ...sessionRoutes])

  render(<FleetSection />)
  fireEvent.click(await screen.findByRole('button', { name: /A001AA77/ }))
  fireEvent.click((await screen.findAllByText(/DS-000003/))[0])

  expect(await screen.findByText('проверить насос')).toBeTruthy()
  expect(screen.getByText(ru.chief.session.status.yellow)).toBeTruthy()
  expect(screen.getByText(/T-77/)).toBeTruthy()
  expect(screen.getByText(/\$0\.0123/)).toBeTruthy()
  expect(await screen.findByText(ru.journal.empty)).toBeTruthy()
  expect(screen.queryByText(/сценари/i)).toBeNull()
  expect(screen.queryByText(/S11/)).toBeNull()
})

test('back returns from the session to the vehicle and from the vehicle to the fleet', async () => {
  mockApi([fleetRoute, vehicleRoute([point(1, 0.2)]), ...sessionRoutes])

  render(<FleetSection />)
  fireEvent.click(await screen.findByRole('button', { name: /A001AA77/ }))
  fireEvent.click((await screen.findAllByText(/DS-000003/))[0])
  await screen.findByText('проверить насос')
  fireEvent.click(screen.getByRole('button', { name: ru.shell.back }))
  await screen.findByTestId('score-chart')
  fireEvent.click(screen.getByRole('button', { name: ru.shell.back }))

  expect(await screen.findByTestId('group-quarantine')).toBeTruthy()
})
