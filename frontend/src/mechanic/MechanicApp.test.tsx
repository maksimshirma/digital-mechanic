import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { apiJson } from '../api/client.ts'
import '../i18n.ts'
import ru from '../locales/ru.json'
import { calls, json, mockApi } from '../test/fetchMock.ts'
import { MechanicApp } from './MechanicApp.tsx'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

function routes(demo = { available: true, on: false }) {
  return [
    { path: '/api/vehicles', reply: () => json([]) },
    { path: '/api/demo', reply: () => json(demo) },
    {
      method: 'PUT',
      path: '/api/demo',
      reply: (init: RequestInit) => json({ available: true, ...JSON.parse(String(init.body)) }),
    },
  ]
}

async function openMenu() {
  fireEvent.click(await screen.findByRole('button', { name: ru.shell.menu }))
}

test('demo switch is shown when demo mode is available and turns it on', async () => {
  const mock = mockApi(routes())
  render(<MechanicApp onLogout={() => {}} />)
  await act(async () => {})
  await openMenu()

  const toggle = await screen.findByRole('switch', { name: ru.demo.switch })
  fireEvent.click(toggle)

  await vi.waitFor(() => expect((toggle as HTMLInputElement).checked).toBe(true))
  expect(calls(mock, 'PUT', '/api/demo')).toHaveLength(1)
})

test('demo switch is hidden when DEMO_MODE=false', async () => {
  mockApi(routes({ available: false, on: false }))
  render(<MechanicApp onLogout={() => {}} />)
  await act(async () => {})
  await openMenu()

  expect(await screen.findByRole('menuitem', { name: ru.shell.logout })).toBeTruthy()
  expect(screen.queryByRole('switch', { name: ru.demo.switch })).toBeNull()
})

test('offline browser shows no connection', async () => {
  mockApi(routes())
  render(<MechanicApp onLogout={() => {}} />)

  await act(async () => {
    window.dispatchEvent(new Event('offline'))
  })
  expect(screen.getByText(ru.common.offline)).toBeTruthy()

  await act(async () => {
    window.dispatchEvent(new Event('online'))
  })
  expect(screen.queryByText(ru.common.offline)).toBeNull()
})

test('a request that does not reach the server shows no connection until the next one does', async () => {
  mockApi(routes())
  render(<MechanicApp onLogout={() => {}} />)
  await act(async () => {})

  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('network')))
  await act(async () => {
    await apiJson('/vehicles').catch(() => undefined)
  })
  expect(screen.getByText(ru.common.offline)).toBeTruthy()

  mockApi(routes())
  await act(async () => {
    await apiJson('/vehicles')
  })
  expect(screen.queryByText(ru.common.offline)).toBeNull()
})
