import { afterEach, expect, test, vi } from 'vitest'
import { parseVoice, RecognitionError, webSpeechRecognizer } from './recognizer.ts'

afterEach(() => {
  vi.unstubAllGlobals()
})

test.each([
  ['Можно ли ехать своим ходом отправить', 'Можно ли ехать своим ходом', true],
  ['Можно ли ехать своим ходом, Отправить.', 'Можно ли ехать своим ходом', true],
  ['отправить', '', true],
  ['Что проверить', 'Что проверить', false],
  ['Можно отправить машину на базу', 'Можно отправить машину на базу', false],
  ['Как переотправить', 'Как переотправить', false],
])('"%s" -> "%s", send=%s', (phrase, text, send) => {
  expect(parseVoice(phrase)).toEqual({ text, send })
})

class FakeSpeech {
  static last: FakeSpeech | null = null
  lang = ''
  continuous = true
  interimResults = true
  maxAlternatives = 0
  onresult: ((event: unknown) => void) | null = null
  onerror: ((event: { error: string }) => void) | null = null
  onend: (() => void) | null = null
  start = vi.fn()
  stop = vi.fn()
  constructor() {
    FakeSpeech.last = this
  }
}

test('no Web Speech API means no recognizer', () => {
  expect(webSpeechRecognizer()).toBeNull()
})

test('one phrase in Russian is recognised', async () => {
  vi.stubGlobal('webkitSpeechRecognition', FakeSpeech)
  const recognizer = webSpeechRecognizer()!

  const phrase = recognizer.listen()
  const speech = FakeSpeech.last!
  speech.onresult?.({ results: [[{ transcript: 'Проверить форсунки' }]] })
  speech.onend?.()

  await expect(phrase).resolves.toBe('Проверить форсунки')
  expect(speech.lang).toBe('ru-RU')
  expect(speech.continuous).toBe(false)
  expect(speech.start).toHaveBeenCalled()
})

test('microphone denial is reported as denied', async () => {
  vi.stubGlobal('SpeechRecognition', FakeSpeech)
  const phrase = webSpeechRecognizer()!.listen()

  FakeSpeech.last!.onerror?.({ error: 'not-allowed' })
  FakeSpeech.last!.onend?.()

  const error = await phrase.catch((e: unknown) => e)
  expect(error).toBeInstanceOf(RecognitionError)
  expect((error as RecognitionError).denied).toBe(true)
})
