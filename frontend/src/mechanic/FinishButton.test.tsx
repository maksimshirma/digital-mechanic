import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import '../i18n.ts'
import ru from '../locales/ru.json'
import { calls, mockApi } from '../test/fetchMock.ts'
import { flowRoutes, MAZ, SESSION } from '../test/flow.ts'
import { MechanicApp } from './MechanicApp.tsx'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const COMPLETE = `/api/sessions/${SESSION}/complete`

async function openCard() {
  render(<MechanicApp onLogout={() => {}} />)
  fireEvent.click(await screen.findByText(MAZ.vehicle_id))
  await screen.findByRole('heading', { name: ru.steps.card })
}

test('finish asks for confirmation, completes the session and returns to vehicle choice', async () => {
  const mock = mockApi(flowRoutes([]))
  await openCard()

  fireEvent.click(screen.getByRole('button', { name: ru.finish.button }))
  const dialog = await screen.findByRole('dialog', { name: ru.finish.title })
  fireEvent.click(within(dialog).getByRole('button', { name: ru.finish.confirm }))

  expect(await screen.findByRole('heading', { name: ru.steps.vehicle })).toBeTruthy()
  expect(calls(mock, 'POST', COMPLETE)).toHaveLength(1)
})

test('cancel keeps the session and the step', async () => {
  const mock = mockApi(flowRoutes([]))
  await openCard()

  fireEvent.click(screen.getByRole('button', { name: ru.finish.button }))
  const dialog = await screen.findByRole('dialog', { name: ru.finish.title })
  fireEvent.click(within(dialog).getByRole('button', { name: ru.finish.cancel }))

  expect(await screen.findByRole('heading', { name: ru.steps.card })).toBeTruthy()
  expect(calls(mock, 'POST', COMPLETE)).toHaveLength(0)
})

test('vehicle choice has no finish button', async () => {
  mockApi(flowRoutes([]))
  render(<MechanicApp onLogout={() => {}} />)
  await screen.findByText(MAZ.vehicle_id)

  expect(screen.queryByRole('button', { name: ru.finish.button })).toBeNull()
})
