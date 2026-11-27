import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { ApiError } from '../api/client.ts'
import '../i18n.ts'
import ru from '../locales/ru.json'
import { ServiceError } from './ServiceError.tsx'

afterEach(cleanup)

test('unavailable service shows a message and retries', () => {
  const retry = vi.fn()
  render(<ServiceError error={new ApiError('unavailable', 503, null, '')} onRetry={retry} />)

  expect(screen.getByText(ru.common.unavailable)).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: ru.common.retry }))
  expect(retry).toHaveBeenCalledOnce()
})

test('network error says there is no connection', () => {
  render(<ServiceError error={new ApiError('network', null, null, 'network')} />)

  expect(screen.getByText(ru.common.offline)).toBeTruthy()
})

test('client error shows the server text', () => {
  render(<ServiceError error={new ApiError('http', 409, null, 'сессия завершена')} />)

  expect(screen.getByText('сессия завершена')).toBeTruthy()
})
