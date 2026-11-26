import { act, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import App from './App.tsx'
import { HEALTH_TIMEOUT_MS } from './health.ts'
import './i18n.ts'
import ru from './locales/ru.json'

function okResponse() {
  return new Response(JSON.stringify({ status: 'ok' }), { status: 200 })
}

afterEach(() => {
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

test('shows the title from the dictionary and a working backend', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(okResponse()))

  render(<App />)

  expect(screen.getByRole('heading').textContent).toBe(ru.shell.title)
  expect(await screen.findByText(new RegExp(ru.shell.health.ok))).toBeTruthy()
})

test('shows unavailable and retries on click', async () => {
  const fetchMock = vi
    .fn()
    .mockRejectedValueOnce(new TypeError('network'))
    .mockResolvedValueOnce(okResponse())
  vi.stubGlobal('fetch', fetchMock)

  render(<App />)
  fireEvent.click(await screen.findByRole('button', { name: ru.shell.health.retry }))

  expect(await screen.findByText(new RegExp(ru.shell.health.ok))).toBeTruthy()
  expect(fetchMock).toHaveBeenCalledTimes(2)
})

test('a hanging request becomes unavailable after the timeout', async () => {
  vi.useFakeTimers()
  vi.stubGlobal(
    'fetch',
    vi.fn(
      (_url: string, init: RequestInit) =>
        new Promise((_resolve, reject) => {
          init.signal?.addEventListener('abort', () => reject(new DOMException('', 'AbortError')))
        }),
    ),
  )

  render(<App />)
  expect(screen.getByText(new RegExp(ru.shell.health.checking))).toBeTruthy()
  await act(async () => {
    await vi.advanceTimersByTimeAsync(HEALTH_TIMEOUT_MS)
  })

  expect(screen.getByText(new RegExp(ru.shell.health.unavailable))).toBeTruthy()
})
