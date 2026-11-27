// Распознавание речи за интерфейсом: Web Speech API сегодня, другой движок — заменой реализации
export interface Recognizer {
  // Одно нажатие — одна фраза: итоговый текст или ошибка
  listen(): Promise<string>
  stop(): void
}

export class RecognitionError extends Error {
  // Нет доступа к микрофону: голос в этой вкладке больше не предлагаем
  readonly denied: boolean

  constructor(code: string) {
    super(code)
    this.denied = code === 'not-allowed' || code === 'service-not-allowed' || code === 'audio-capture'
  }
}

type SpeechResultEvent = { results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal?: boolean }> }

type SpeechRecognitionLike = {
  lang: string
  continuous: boolean
  interimResults: boolean
  maxAlternatives: number
  onresult: ((event: SpeechResultEvent) => void) | null
  onerror: ((event: { error: string }) => void) | null
  onend: (() => void) | null
  start(): void
  stop(): void
}

type SpeechRecognitionClass = new () => SpeechRecognitionLike

function speechClass(): SpeechRecognitionClass | null {
  const scope = globalThis as unknown as {
    SpeechRecognition?: SpeechRecognitionClass
    webkitSpeechRecognition?: SpeechRecognitionClass
  }
  return scope.SpeechRecognition ?? scope.webkitSpeechRecognition ?? null
}

// null — браузер не умеет распознавать речь (например, Firefox)
export function webSpeechRecognizer(lang = 'ru-RU'): Recognizer | null {
  const Speech = speechClass()
  if (!Speech) return null
  let active: SpeechRecognitionLike | null = null
  return {
    listen() {
      return new Promise((resolve, reject) => {
        const recognition = new Speech()
        active = recognition
        recognition.lang = lang
        recognition.continuous = false
        recognition.interimResults = false
        recognition.maxAlternatives = 1
        let text = ''
        let failed = false
        recognition.onresult = (event) => {
          text = Array.from(event.results)
            .map((result) => result[0]?.transcript ?? '')
            .join(' ')
            .trim()
        }
        recognition.onerror = (event) => {
          failed = true
          reject(new RecognitionError(event.error))
        }
        recognition.onend = () => {
          active = null
          if (!failed) resolve(text)
        }
        recognition.start()
      })
    },
    stop() {
      active?.stop()
    },
  }
}

// Слово «отправить» последним в фразе, отдельным словом
const SEND_COMMAND = /(?:^|[\s,.;:!?—-]+)отправить[\s.!?]*$/iu

// «… отправить» в конце фразы — команда: слово отрезается, сообщение уходит сразу
export function parseVoice(text: string): { text: string; send: boolean } {
  const trimmed = text.trim()
  if (!SEND_COMMAND.test(trimmed)) return { text: trimmed, send: false }
  return { text: trimmed.replace(SEND_COMMAND, '').trim(), send: true }
}
