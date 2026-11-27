import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { useState } from 'react'
import { afterEach, expect, test, vi } from 'vitest'
import '../i18n.ts'
import ru from '../locales/ru.json'
import { calls, json, mockApi } from '../test/fetchMock.ts'
import { sse } from '../test/sse.ts'
import { AgentThread } from './AgentThread.tsx'
import { ChatInput, MAX_PHOTOS } from './ChatInput.tsx'
import { useAgent } from './useAgent.ts'

vi.mock('../photos/compress.ts', () => ({
  compressToDataUrl: vi.fn(async (file: File) => `data:image/jpeg;base64,${file.name}`),
}))

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const STREAM = '/api/sessions/DS-000001/agent/stream'
const onLimit = vi.fn()

function Chat() {
  const agent = useAgent({ sessionId: 'DS-000001', onLimit })
  const [text, setText] = useState('')
  return (
    <>
      <AgentThread agent={agent} />
      <ChatInput
        disabled={agent.running}
        text={text}
        onText={setText}
        onSend={(value, images) => void agent.send({ kind: 'chat', text: value, images })}
        recognizer={null}
      />
    </>
  )
}

function answer(text: string, extra: Record<string, unknown> = {}) {
  return sse(['text', { text, ...extra }], ['done', { steps: 1, limit_reached: false }])
}

function bodies(mock: ReturnType<typeof mockApi>) {
  return calls(mock, 'POST', STREAM).map(([, init]) => JSON.parse(String(init!.body)))
}

async function ask(text: string) {
  fireEvent.change(screen.getByLabelText(ru.chat.placeholder), { target: { value: text } })
  fireEvent.click(screen.getByRole('button', { name: ru.chat.send }))
  await screen.findByText(text)
}

function attach(...names: string[]) {
  const input = document.querySelector('input[type=file]') as HTMLInputElement
  fireEvent.change(input, { target: { files: names.map((name) => new File(['x'], name, { type: 'image/jpeg' })) } })
}

test('text message goes with the tab history and the answer streams back', async () => {
  let n = 0
  const mock = mockApi([
    { path: '/api/library/documents', reply: () => json([]) },
    { method: 'POST', path: STREAM, reply: () => answer(`Ответ ${++n}`) },
  ])
  render(<Chat />)

  await ask('Первый вопрос')
  await screen.findByText('Ответ 1')
  await ask('Второй вопрос')
  await screen.findByText('Ответ 2')

  const [first, second] = bodies(mock)
  expect(first).toMatchObject({ kind: 'chat', text: 'Первый вопрос', history: [], images: [] })
  expect(second.history).toEqual([
    { role: 'user', content: 'Первый вопрос' },
    { role: 'assistant', content: 'Ответ 1' },
  ])
})

test('up to three photos go with the message as JPEG data URLs', async () => {
  const mock = mockApi([
    { path: '/api/library/documents', reply: () => json([]) },
    { method: 'POST', path: STREAM, reply: () => answer('Вижу течь') },
  ])
  render(<Chat />)

  attach('a.jpg', 'b.jpg', 'c.jpg', 'd.jpg')
  await screen.findByRole('img', { name: 'Фото 3' })
  expect(screen.queryByRole('img', { name: 'Фото 4' })).toBeNull()
  const attachButton = screen.getByLabelText(ru.chat.attach).closest('label')!
  expect(attachButton.getAttribute('aria-disabled')).toBe('true')
  await ask('Что на фото?')

  const [body] = bodies(mock)
  expect(body.images).toHaveLength(MAX_PHOTOS)
  expect(body.images[0]).toBe('data:image/jpeg;base64,a.jpg')
})

test('a photo can be removed before sending', async () => {
  const mock = mockApi([
    { path: '/api/library/documents', reply: () => json([]) },
    { method: 'POST', path: STREAM, reply: () => answer('ok') },
  ])
  render(<Chat />)

  attach('a.jpg', 'b.jpg')
  fireEvent.click(await screen.findByRole('button', { name: 'Убрать фото 1' }))
  await ask('Вопрос')

  expect(bodies(mock)[0].images).toEqual(['data:image/jpeg;base64,b.jpg'])
})

test('subscription limit is shown as an ordinary answer', async () => {
  mockApi([
    { path: '/api/library/documents', reply: () => json([]) },
    {
      method: 'POST',
      path: STREAM,
      reply: () => answer('Лимит подписки исчерпан, обратитесь к администратору.', { subscription_limit: true }),
    },
  ])
  render(<Chat />)

  await ask('Вопрос')

  expect(await screen.findByText('Лимит подписки исчерпан, обратитесь к администратору.')).toBeTruthy()
  expect(onLimit).toHaveBeenCalled()
})

test('after an error the retry keeps the chat history', async () => {
  let n = 0
  const replies = [
    () => answer('Ответ 1'),
    () => sse(['error', { message: 'Ответ прерван, повторите' }]),
    () => answer('Ответ 2'),
  ]
  const mock = mockApi([
    { path: '/api/library/documents', reply: () => json([]) },
    { method: 'POST', path: STREAM, reply: () => replies[n++]() },
  ])
  render(<Chat />)

  await ask('Первый')
  await screen.findByText('Ответ 1')
  await ask('Второй')
  fireEvent.click(await screen.findByRole('button', { name: ru.common.retry }))
  await screen.findByText('Ответ 2')

  const [, failed, retried] = bodies(mock)
  expect(retried).toEqual(failed)
  expect(retried.history).toHaveLength(2)
  expect(screen.getByText('Первый')).toBeTruthy()
  expect(screen.getByText('Ответ 1')).toBeTruthy()
})
