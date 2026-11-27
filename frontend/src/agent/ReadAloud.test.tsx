import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import '../i18n.ts'
import ru from '../locales/ru.json'
import { MechanicApp } from '../mechanic/MechanicApp.tsx'
import { mockApi } from '../test/fetchMock.ts'
import { flowRoutes, reachVerdict, STREAM, useFlowTimers } from '../test/flow.ts'
import { sse, verdict, verdictReply } from '../test/sse.ts'

vi.mock('../photos/compress.ts', () => ({
  compressToDataUrl: vi.fn().mockResolvedValue('data:image/jpeg;base64,AAAA'),
  compressImage: vi.fn().mockResolvedValue(new Blob(['x'], { type: 'image/jpeg' })),
}))

class FakeUtterance {
  lang = ''
  voice: { lang: string } | null = null
  onend: (() => void) | null = null
  onerror: (() => void) | null = null
  text: string
  constructor(text: string) {
    this.text = text
  }
}

type Synth = ReturnType<typeof stubSynth>

function stubSynth(voices: { lang: string }[]) {
  const spoken: FakeUtterance[] = []
  const synth = {
    speak: vi.fn((utterance: FakeUtterance) => spoken.push(utterance)),
    cancel: vi.fn(() => spoken.at(-1)?.onerror?.()),
    getVoices: () => voices,
    addEventListener: () => {},
    removeEventListener: () => {},
  }
  vi.stubGlobal('speechSynthesis', synth)
  vi.stubGlobal('SpeechSynthesisUtterance', FakeUtterance)
  return { synth, spoken }
}

beforeEach(useFlowTimers)

afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

const reads = () => screen.queryAllByRole('button', { name: ru.readAloud.start })

test('the verdict is read aloud: conclusion, urgency and steps, no sources, and it can be stopped', async () => {
  const { synth, spoken }: Synth = stubSynth([{ lang: 'ru-RU' }])
  mockApi(flowRoutes([{ method: 'POST', path: STREAM, reply: () => verdictReply('yellow') }]))
  render(<MechanicApp onLogout={() => {}} />)
  await reachVerdict()

  fireEvent.click(screen.getByRole('button', { name: ru.readAloud.start }))
  expect(spoken).toHaveLength(1)
  expect(spoken[0].text).toBe('Выявлено отклонение в работе двигателя: Форсунки. Срочность: средняя. 1. Проверить форсунки.')
  expect(spoken[0].text).not.toContain('ЯМЗ')
  expect(spoken[0].lang).toBe('ru-RU')

  fireEvent.click(await screen.findByRole('button', { name: ru.readAloud.stop }))
  expect(synth.cancel).toHaveBeenCalled()
  expect(await screen.findByRole('button', { name: ru.readAloud.start })).toBeTruthy()
  // Автоозвучки нет: чтение шло только по нажатию
  expect(spoken).toHaveLength(1)
})

test('a chat answer gets its own button once the stream is over', async () => {
  const { spoken } = stubSynth([{ lang: 'ru-RU' }])
  let answers = 0
  mockApi(
    flowRoutes([
      {
        method: 'POST',
        path: STREAM,
        reply: () =>
          answers++ === 0
            ? verdictReply('green')
            : sse(['text', { text: 'Можно ехать, но проверьте масло.' }], ['done', { steps: 1, limit_reached: false }]),
      },
    ]),
  )
  render(<MechanicApp onLogout={() => {}} />)
  await reachVerdict()
  const input = screen.getByRole('textbox')
  fireEvent.change(input, { target: { value: 'Можно ехать?' } })
  fireEvent.submit(input.closest('form')!)

  await screen.findByText('Можно ехать, но проверьте масло.')
  await waitFor(() => expect(reads()).toHaveLength(2))
  fireEvent.click(reads()[1])
  expect(spoken.at(-1)?.text).toBe('Можно ехать, но проверьте масло.')
})

test('a new reading interrupts the current one', async () => {
  const { spoken } = stubSynth([{ lang: 'ru-RU' }])
  mockApi(flowRoutes([{ method: 'POST', path: STREAM, reply: () => verdictReply('green') }]))
  render(<MechanicApp onLogout={() => {}} />)
  await reachVerdict()
  fireEvent.click(reads()[0])
  expect(spoken).toHaveLength(1)
  fireEvent.click(await screen.findByRole('button', { name: ru.readAloud.stop }))
  fireEvent.click(await screen.findByRole('button', { name: ru.readAloud.start }))
  expect(spoken).toHaveLength(2)
})

test('without speech synthesis there is no button', async () => {
  mockApi(flowRoutes([{ method: 'POST', path: STREAM, reply: () => verdictReply('green') }]))
  render(<MechanicApp onLogout={() => {}} />)
  await reachVerdict()
  expect(reads()).toHaveLength(0)
  expect(screen.queryByRole('button', { name: ru.readAloud.stop })).toBeNull()
})

test('without a Russian voice there is no button', async () => {
  stubSynth([{ lang: 'en-US' }])
  mockApi(flowRoutes([{ method: 'POST', path: STREAM, reply: () => sse(['text', { text: '{}', verdict: verdict('green') }], ['done', { steps: 1, limit_reached: false }]) }]))
  render(<MechanicApp onLogout={() => {}} />)
  await reachVerdict()
  expect(reads()).toHaveLength(0)
})
