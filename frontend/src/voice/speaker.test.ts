import { afterEach, expect, test, vi } from 'vitest'
import { webSpeaker } from './speaker.ts'

afterEach(() => {
  vi.unstubAllGlobals()
})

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

function stubSynth(voices: { lang: string }[]) {
  const spoken: FakeUtterance[] = []
  const listeners = new Set<() => void>()
  const synth = {
    speak: vi.fn((utterance: FakeUtterance) => spoken.push(utterance)),
    // Отмена прерывает текущее чтение: у него срабатывает onerror
    cancel: vi.fn(() => spoken.at(-1)?.onerror?.()),
    getVoices: () => voices,
    addEventListener: (_: string, listener: () => void) => listeners.add(listener),
    removeEventListener: (_: string, listener: () => void) => listeners.delete(listener),
  }
  vi.stubGlobal('speechSynthesis', synth)
  vi.stubGlobal('SpeechSynthesisUtterance', FakeUtterance)
  return { synth, spoken, listeners }
}

test('no speech synthesis means no speaker', () => {
  expect(webSpeaker()).toBeNull()
})

test('available only when a Russian voice exists', () => {
  stubSynth([{ lang: 'en-US' }])
  expect(webSpeaker()!.available()).toBe(false)
  stubSynth([{ lang: 'en-US' }, { lang: 'ru_RU' }])
  expect(webSpeaker()!.available()).toBe(true)
})

test('speak reads in Russian with the Russian voice and ends with the reading', async () => {
  const ru = { lang: 'ru-RU' }
  const { spoken } = stubSynth([{ lang: 'en-US' }, ru])
  const done = vi.fn()

  const reading = webSpeaker()!.speak('Всё в норме').then(done)
  expect(spoken).toHaveLength(1)
  expect(spoken[0]).toMatchObject({ text: 'Всё в норме', lang: 'ru-RU', voice: ru })
  expect(done).not.toHaveBeenCalled()

  spoken[0].onend?.()
  await reading
  expect(done).toHaveBeenCalled()
})

test('a new speak interrupts the current reading', async () => {
  const { synth, spoken } = stubSynth([{ lang: 'ru-RU' }])
  const speaker = webSpeaker()!
  const first = speaker.speak('Первое')
  void speaker.speak('Второе')

  await first
  expect(synth.cancel).toHaveBeenCalledTimes(2)
  expect(spoken.map((u) => u.text)).toEqual(['Первое', 'Второе'])
})

test('stop cancels the reading and the promise ends', async () => {
  const { synth } = stubSynth([{ lang: 'ru-RU' }])
  const speaker = webSpeaker()!
  const reading = speaker.speak('Текст')
  speaker.stop()

  await reading
  expect(synth.cancel).toHaveBeenCalledTimes(2)
})

test('subscribe is notified when voices change and can unsubscribe', () => {
  const { listeners } = stubSynth([])
  const speaker = webSpeaker()!
  const listener = vi.fn()
  const off = speaker.subscribe(listener)

  listeners.forEach((l) => l())
  expect(listener).toHaveBeenCalledTimes(1)
  off()
  expect(listeners.size).toBe(0)
})
