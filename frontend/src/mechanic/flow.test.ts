import { expect, test } from 'vitest'
import { previous, START, type Diagnosis, type Step } from './flow.ts'

const diagnosis: Diagnosis = {
  vehicle: { vehicle_id: 'M333YK47', garage_no: 'Г-101', make: 'МАЗ', model: null, engine_model: 'ЯМЗ' },
  sessionId: 'DS-000001',
}

test('back walks the steps one by one and keeps the session', () => {
  const draft: Step = { name: 'draft', diagnosis }
  const chain: string[] = []
  let step: Step | null = draft
  while (step) {
    chain.push(step.name)
    step = previous(step)
  }

  expect(chain).toEqual(['draft', 'result', 'setup', 'stand', 'card', 'vehicle'])
  expect(previous({ name: 'card', diagnosis })).toEqual(START)
  expect(previous({ name: 'result', diagnosis })).toEqual({ name: 'setup', diagnosis })
  expect(previous({ name: 'setup', diagnosis })).toEqual({ name: 'stand', diagnosis })
})
