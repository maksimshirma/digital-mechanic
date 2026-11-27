import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { apiJson } from './api/client.ts'
import App from './App.tsx'
import './i18n.ts'
import ru from './locales/ru.json'
import { calls, empty, json, mockApi } from './test/fetchMock.ts'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const mechanicRoutes = [
  { path: '/api/vehicles', reply: () => json([]) },
  { path: '/api/demo', reply: () => json({ available: false, on: false }) },
]

async function signIn() {
  fireEvent.change(await screen.findByLabelText(ru.login.code), { target: { value: 'demo' } })
  fireEvent.click(screen.getByRole('button', { name: ru.login.submit }))
}

test('without a cookie the login screen opens', async () => {
  mockApi([{ path: '/api/auth/me', reply: () => json({ detail: 'no' }, 401) }])

  render(<App />)

  expect(await screen.findByRole('button', { name: ru.login.submit })).toBeTruthy()
})

test('a correct code opens vehicle choice', async () => {
  let signedIn = false
  mockApi([
    { path: '/api/auth/me', reply: () => (signedIn ? json({ role: 'mechanic' }) : json({}, 401)) },
    {
      method: 'POST',
      path: '/api/auth/login',
      reply: () => {
        signedIn = true
        return empty()
      },
    },
    ...mechanicRoutes,
  ])

  render(<App />)
  await signIn()

  expect(await screen.findByRole('heading', { name: ru.steps.vehicle })).toBeTruthy()
})

test('a wrong code shows an error and keeps the login screen', async () => {
  mockApi([
    { path: '/api/auth/me', reply: () => json({}, 401) },
    { method: 'POST', path: '/api/auth/login', reply: () => json({ detail: 'x' }, 401) },
  ])

  render(<App />)
  await signIn()

  expect(await screen.findByText(ru.login.wrong)).toBeTruthy()
})

test('too many attempts show the wait time', async () => {
  mockApi([
    { path: '/api/auth/me', reply: () => json({}, 401) },
    {
      method: 'POST',
      path: '/api/auth/login',
      reply: () => json({ detail: 'x' }, 429, { 'Retry-After': '42' }),
    },
  ])

  render(<App />)
  await signIn()

  expect(await screen.findByText(/42/)).toBeTruthy()
})

test('logout returns to the login screen', async () => {
  const mock = mockApi([
    { path: '/api/auth/me', reply: () => json({ role: 'mechanic' }) },
    { method: 'POST', path: '/api/auth/logout', reply: () => empty() },
    ...mechanicRoutes,
  ])

  render(<App />)
  fireEvent.click(await screen.findByRole('button', { name: ru.shell.menu }))
  fireEvent.click(await screen.findByRole('menuitem', { name: ru.shell.logout }))

  expect(await screen.findByRole('button', { name: ru.login.submit })).toBeTruthy()
  expect(calls(mock, 'POST', '/api/auth/logout')).toHaveLength(1)
})

test('401 on any request returns to the login screen', async () => {
  mockApi([
    { path: '/api/auth/me', reply: () => json({ role: 'mechanic' }) },
    { path: '/api/anything', reply: () => json({ detail: 'x' }, 401) },
    ...mechanicRoutes,
  ])

  render(<App />)
  await screen.findByRole('heading', { name: ru.steps.vehicle })
  await act(async () => {
    await apiJson('/anything').catch(() => undefined)
  })

  expect(await screen.findByRole('button', { name: ru.login.submit })).toBeTruthy()
})

test('the chief role opens the three chief sections', async () => {
  mockApi([
    { path: '/api/auth/me', reply: () => json({ role: 'chief' }) },
    { path: '/api/chief/fleet', reply: () => json([]) },
    { path: '/api/subscription/usage', reply: () => json({
      spent_usd: 0.1, limit_usd: 1, share: 0.1, warning: false, cycles: 1,
      period_start: '2026-11-27T00:00:00+03:00', period_end: '2026-11-28T00:00:00+03:00',
    }) },
  ])

  render(<App />)

  for (const name of Object.values(ru.chief.sections)) {
    expect(await screen.findByRole('tab', { name })).toBeTruthy()
  }
})

test('the mechanic role does not see the chief sections', async () => {
  mockApi([{ path: '/api/auth/me', reply: () => json({ role: 'mechanic' }) }, ...mechanicRoutes])

  render(<App />)
  await screen.findByRole('heading', { name: ru.steps.vehicle })

  expect(screen.queryByRole('tab', { name: ru.chief.sections.fleet })).toBeNull()
})
