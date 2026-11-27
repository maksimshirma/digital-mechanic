import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import '../i18n.ts'
import ru from '../locales/ru.json'
import { json, mockApi } from '../test/fetchMock.ts'
import type { Step } from './flow.ts'
import { MechanicProvider, useMechanic } from './MechanicContext.tsx'
import { StepBanner } from './StepBanner.tsx'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const diagnosis = {
  vehicle: { vehicle_id: 'M1', garage_no: 'Г-1', make: 'МАЗ', model: null, engine_model: 'ЯМЗ' },
  sessionId: 'DS-000001',
}

function Probe({ step }: { step: Step }) {
  const { markLimit } = useMechanic()
  return (
    <>
      <button onClick={markLimit}>limit</button>
      <StepBanner step={step} />
    </>
  )
}

function renderAt(step: Step) {
  mockApi([{ path: '/api/demo', reply: () => json({ available: false, on: false }) }])
  return render(
    <MechanicProvider>
      <Probe step={step} />
    </MechanicProvider>,
  )
}

test('limit banner appears on the analysis step after the first limit answer', async () => {
  renderAt({ name: 'setup', diagnosis })
  expect(screen.queryByText(ru.limit.banner)).toBeNull()

  await act(async () => fireEvent.click(screen.getByRole('button', { name: 'limit' })))

  expect(screen.getByText(ru.limit.banner)).toBeTruthy()
})

test('limit banner is not shown on vehicle choice', async () => {
  renderAt({ name: 'vehicle' })

  await act(async () => fireEvent.click(screen.getByRole('button', { name: 'limit' })))

  expect(screen.queryByText(ru.limit.banner)).toBeNull()
})
