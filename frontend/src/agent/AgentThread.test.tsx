import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import '../i18n.ts'
import ru from '../locales/ru.json'
import { calls, json, mockApi, type Route } from '../test/fetchMock.ts'
import { sse, verdict, verdictReply } from '../test/sse.ts'
import { AgentThread } from './AgentThread.tsx'
import { parseEvent } from './stream.ts'
import { useAgent, type AgentRequest } from './useAgent.ts'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const STREAM = '/api/sessions/DS-000001/agent/stream'
const onLimit = vi.fn()

function Harness({ request = { kind: 'button' } as AgentRequest }) {
  const agent = useAgent({ sessionId: 'DS-000001', onLimit })
  return (
    <>
      <button onClick={() => void agent.send(request)}>go</button>
      <AgentThread agent={agent} />
    </>
  )
}

function routes(...stream: Route['reply'][]): Route[] {
  let call = 0
  return [
    { path: '/api/library/documents', reply: () => json([{ id: 'doc-1', title: 'ЯМЗ-236М2 РЭ' }]) },
    { method: 'POST', path: STREAM, reply: (init, url) => stream[Math.min(call++, stream.length - 1)](init, url) },
  ]
}

function go() {
  fireEvent.click(screen.getByRole('button', { name: 'go' }))
}

test('one SSE block parses into an event', () => {
  expect(parseEvent('event: status\ndata: {"tool":"run_diagnostics"}')).toEqual({
    event: 'status',
    data: { tool: 'run_diagnostics' },
  })
  expect(parseEvent(': comment')).toBeNull()
})

test.each([
  ['green', 'normal', ru.verdict.status.green],
  ['yellow', 'anomaly', ru.verdict.status.yellow],
  ['gray', 'failed', ru.verdict.status.gray],
] as const)('%s verdict of kind %s gets its own card colour', async (status, kind, label) => {
  mockApi(routes(() => verdictReply(status)))
  render(<Harness />)

  go()

  const card = await screen.findByRole('region', { name: ru.verdict.title })
  expect(card.getAttribute('data-status')).toBe(status)
  expect(card.getAttribute('data-kind')).toBe(kind)
  expect(within(card).getByText(label)).toBeTruthy()
  expect(within(card).getByText(verdict(status).code.headline)).toBeTruthy()
})

function titles() {
  return screen.getAllByRole('heading', { level: 3 }).map((heading) => heading.textContent)
}

test('anomaly shows every field in the fixed order with no folded blocks', async () => {
  mockApi(routes(() => verdictReply('yellow')))
  render(<Harness />)

  go()

  await screen.findByRole('region', { name: ru.verdict.title })
  const { fields } = ru.verdict
  expect(titles()).toEqual([
    fields.signs,
    fields.causes,
    fields.risks,
    fields.usage,
    fields.repair,
    fields.limitations,
    fields.sources,
  ])
  expect(screen.queryAllByRole('button')).toHaveLength(1) // только «go»: раскрываемых блоков нет
  expect(screen.getByText('Проверить форсунки')).toBeTruthy()
  expect(screen.getByText('Уверенность: 73%')).toBeTruthy()
  expect(screen.getByText('Срочность: средняя')).toBeTruthy()
  expect(screen.queryByText(ru.verdict.lowConfidence)).toBeNull()
})

test('normal shows recommendations and limitations, empty field says there is no data', async () => {
  mockApi(routes(() => verdictReply('green')))
  render(<Harness />)

  go()

  await screen.findByRole('region', { name: ru.verdict.title })
  expect(titles()).toEqual([ru.verdict.fields.recommendations, ru.verdict.fields.limitations])
  expect(screen.getByText('данных недостаточно')).toBeTruthy()
})

test('insufficient shows the defect recommendation and limitations', async () => {
  const reply = verdictReply('gray', { code: { ...verdict('gray').code, kind: 'insufficient', retry_record: false } })
  mockApi(routes(() => reply))
  render(<Harness />)

  go()

  await screen.findByRole('region', { name: ru.verdict.title })
  expect(titles()).toEqual([ru.verdict.fields.recommendation, ru.verdict.fields.limitations])
  expect(screen.getByText(ru.verdict.defectRecommendation)).toBeTruthy()
  expect(screen.getByText('Причину определить нельзя')).toBeTruthy()
})

test('insufficient with a fault named by ML shows its kind and observed signs', async () => {
  const code = {
    ...verdict('gray').code,
    kind: 'insufficient' as const,
    retry_record: false,
    confidence: 48,
    title: 'Форсунки',
    description: 'Стук на холостом ходу',
  }
  mockApi(routes(() => verdictReply('gray', { code })))
  render(<Harness />)

  go()

  await screen.findByRole('region', { name: ru.verdict.title })
  expect(titles()).toEqual([
    ru.verdict.fields.kind,
    ru.verdict.fields.signs,
    ru.verdict.fields.recommendation,
    ru.verdict.fields.limitations,
  ])
  expect(screen.getByText('Форсунки')).toBeTruthy()
  expect(screen.getByText('Стук на холостом ходу')).toBeTruthy()
  expect(screen.getByText('Уверенность: 48%')).toBeTruthy()
})

test('figures of a chat answer are shown under it with caption and page', async () => {
  const figure = { id: 'doc-1~p0023-7', caption: 'Рис. 8. Проверка натяжения ремня', document: 'ЯМЗ-236М2 РЭ', page: 23 }
  mockApi(routes(() => sse(['text', { text: 'Рисунок ниже', figures: [figure] }], ['done', { steps: 2, limit_reached: false }])))
  render(<Harness request={{ kind: 'chat', text: 'Покажи рис. 8' }} />)

  go()

  const image = await screen.findByRole('img', { name: figure.caption })
  expect(image.getAttribute('src')).toBe('/api/figures/doc-1~p0023-7')
  expect(screen.getByText('Рис. 8. Проверка натяжения ремня — ЯМЗ-236М2 РЭ, стр. 23')).toBeTruthy()
  expect(image.closest('a')?.getAttribute('target')).toBe('_blank')
})

test('failed verdict has no fields at all', async () => {
  mockApi(routes(() => verdictReply('gray')))
  render(<Harness />)

  go()

  await screen.findByRole('region', { name: ru.verdict.title })
  expect(screen.queryAllByRole('heading', { level: 3 })).toHaveLength(0)
  expect(screen.queryByText(/Уверенность/)).toBeNull()
})

test('low confidence adds a phrase right under the percent', async () => {
  const base = verdict('yellow')
  mockApi(routes(() => verdictReply('yellow', { code: { ...base.code, confidence: 41, low_confidence: true } })))
  render(<Harness />)

  go()

  expect(await screen.findByText('Уверенность: 41%')).toBeTruthy()
  expect(screen.getByText(ru.verdict.lowConfidence)).toBeTruthy()
})

test('source link opens the PDF on its page in a new tab', async () => {
  mockApi(routes(() => verdictReply('yellow')))
  render(<Harness />)

  go()

  const link = await screen.findByRole('link', { name: /ЯМЗ-236М2 РЭ, стр\. 12/ })
  expect(link.getAttribute('href')).toBe('/api/documents/doc-1/file#page=12')
  expect(link.getAttribute('target')).toBe('_blank')
})

test('statuses are shown while the agent works', async () => {
  let release: (response: Response) => void = () => {}
  mockApi(routes(() => new Promise<Response>((resolve) => (release = resolve))))
  render(<Harness />)

  go()

  expect(await screen.findByRole('status')).toBeTruthy()
  release(verdictReply('green'))
  expect(await screen.findByRole('region', { name: ru.verdict.title })).toBeTruthy()
  expect(screen.queryByRole('status')).toBeNull()
})

test('error event offers retry with the same request and history', async () => {
  const mock = mockApi(
    routes(
      () => sse(['status', { step: 1 }], ['error', { message: 'Ответ прерван, повторите' }]),
      () => sse(['text', { text: 'Ответ' }], ['done', { steps: 1, limit_reached: false }]),
    ),
  )
  render(<Harness request={{ kind: 'chat', text: 'Можно ехать?' }} />)

  go()
  fireEvent.click(await screen.findByRole('button', { name: ru.common.retry }))

  expect(await screen.findByText('Ответ')).toBeTruthy()
  const [first, second] = calls(mock, 'POST', STREAM).map(([, init]) => JSON.parse(String(init!.body)))
  expect(second).toEqual(first)
  expect(screen.getAllByText('Можно ехать?')).toHaveLength(1)
})

test('unavailable server offers retry', async () => {
  mockApi(routes(() => json({ detail: 'x' }, 503), () => verdictReply('green')))
  render(<Harness />)

  go()
  expect(await screen.findByText(ru.common.unavailable)).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: ru.common.retry }))

  expect(await screen.findByRole('region', { name: ru.verdict.title })).toBeTruthy()
})
