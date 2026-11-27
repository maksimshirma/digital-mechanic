import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import '../i18n.ts'
import ru from '../locales/ru.json'
import { calls, json, mockApi, type Route } from '../test/fetchMock.ts'
import { sse, verdictReply } from '../test/sse.ts'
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
  ['green', ru.verdict.status.green],
  ['yellow', ru.verdict.status.yellow],
  ['gray', ru.verdict.status.gray],
] as const)('%s verdict gets its own card colour', async (status, label) => {
  mockApi(routes(() => verdictReply(status)))
  render(<Harness />)

  go()

  const card = await screen.findByRole('region', { name: ru.verdict.title })
  expect(card.getAttribute('data-status')).toBe(status)
  expect(within(card).getByText(label)).toBeTruthy()
  expect(within(card).getByText(`Действие ${status}`)).toBeTruthy()
})

test('checks and sources are open, other blocks are folded', async () => {
  mockApi(routes(() => verdictReply('yellow')))
  render(<Harness />)

  go()

  const expanded = (name: string) =>
    screen.getByRole('button', { name }).getAttribute('aria-expanded')
  await screen.findByRole('region', { name: ru.verdict.title })
  expect(expanded(ru.verdict.blocks.checks)).toBe('true')
  expect(expanded(ru.verdict.blocks.sources)).toBe('true')
  expect(expanded(ru.verdict.blocks.observations)).toBe('false')
  expect(expanded(ru.verdict.blocks.hypotheses)).toBe('false')
  expect(expanded(ru.verdict.blocks.repair)).toBe('false')
  expect(screen.getByText('Срочность: средняя')).toBeTruthy()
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
