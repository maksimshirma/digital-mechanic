import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import type { TicketOffer } from '../agent/types.ts'
import '../i18n.ts'
import ru from '../locales/ru.json'
import { json, mockApi } from '../test/fetchMock.ts'
import { reachVerdict, STREAM, flowRoutes, useFlowTimers } from '../test/flow.ts'
import { sse, verdict } from '../test/sse.ts'
import { MechanicApp } from './MechanicApp.tsx'

vi.mock('../photos/compress.ts', () => ({
  compressToDataUrl: vi.fn().mockResolvedValue('data:image/jpeg;base64,AAAA'),
  compressImage: vi.fn().mockResolvedValue(new Blob(['x'], { type: 'image/jpeg' })),
}))

const OFFER: TicketOffer = { offer: true, message: 'Рекомендуется провести дефектовку.', warning: null, checks: [], draft_ready: true }

beforeEach(useFlowTimers)

afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

type Kind = 'normal' | 'anomaly' | 'insufficient' | 'failed'

const STATUS = { normal: 'green', anomaly: 'yellow', insufficient: 'gray', failed: 'gray' } as const

async function openVerdict(kind: Kind, ticket?: TicketOffer) {
  const base = verdict(STATUS[kind])
  const v = verdict(STATUS[kind], { code: { ...base.code, kind, retry_record: kind === 'failed' }, ...(ticket ? { ticket } : {}) })
  mockApi(
    flowRoutes([
      { method: 'POST', path: STREAM, reply: () => sse(['text', { text: v.code.headline, verdict: v }], ['done', { steps: 2, limit_reached: false }]) },
      { path: /\/api\/sessions\/.*\/draft$/, reply: () => json({}) },
    ]),
  )
  render(<MechanicApp onLogout={() => {}} />)
  await reachVerdict()
}

const finish = () => screen.queryByRole('button', { name: ru.verdict.finish })
const create = () => screen.queryByRole('button', { name: ru.ticket.confirmFirst })
const again = () => screen.queryByRole('button', { name: ru.result.recordAgain })

test.each([
  ['normal', true, false, false],
  ['anomaly', true, true, false],
  ['insufficient', false, true, false],
  ['failed', false, false, true],
] as const)('%s verdict has the buttons from the table', async (kind, hasFinish, hasCreate, hasAgain) => {
  await openVerdict(kind, hasCreate ? OFFER : undefined)

  expect(finish() !== null).toBe(hasFinish)
  expect(create() !== null).toBe(hasCreate)
  expect(again() !== null).toBe(hasAgain)
})

test('finish closes the verdict and leads back to the vehicle choice', async () => {
  await openVerdict('normal')

  fireEvent.click(finish()!)
  fireEvent.click(await screen.findByRole('button', { name: ru.finish.confirm }))

  expect(await screen.findByText(ru.verdict.saved)).toBeTruthy()
  expect(await screen.findByRole('heading', { name: ru.steps.vehicle })).toBeTruthy()
})

test('the ticket offer of the anomaly says to carry out a defect inspection', async () => {
  await openVerdict('anomaly', OFFER)

  expect(screen.getByText(OFFER.message!)).toBeTruthy()
})
