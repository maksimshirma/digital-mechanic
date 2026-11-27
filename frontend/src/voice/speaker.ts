// Озвучка за интерфейсом: Web Speech synthesis сегодня, другой движок — заменой реализации
export interface Speaker {
  // Есть русский голос: без него читать нечем, кнопку не показываем
  available(): boolean
  // Читает по-русски, прерывая текущее чтение; завершается, когда чтение кончилось или прервано
  speak(text: string): Promise<void>
  stop(): void
  // Голоса в браузере подгружаются позже страницы; возвращает отписку
  subscribe(listener: () => void): () => void
}

type VoiceLike = { lang: string }
type UtteranceLike = {
  lang: string
  voice: VoiceLike | null
  onend: (() => void) | null
  onerror: (() => void) | null
}
type SynthLike = {
  speak(utterance: UtteranceLike): void
  cancel(): void
  getVoices(): VoiceLike[]
  addEventListener(type: 'voiceschanged', listener: () => void): void
  removeEventListener(type: 'voiceschanged', listener: () => void): void
}
type UtteranceClass = new (text: string) => UtteranceLike

function speechScope() {
  const scope = globalThis as unknown as { speechSynthesis?: SynthLike; SpeechSynthesisUtterance?: UtteranceClass }
  if (!scope.speechSynthesis || !scope.SpeechSynthesisUtterance) return null
  return { synth: scope.speechSynthesis, Utterance: scope.SpeechSynthesisUtterance }
}

const isRussian = (voice: VoiceLike) => voice.lang.toLowerCase().replace('_', '-').startsWith('ru')

// null — браузер не умеет синтез речи
export function webSpeaker(): Speaker | null {
  const scope = speechScope()
  if (!scope) return null
  const { synth, Utterance } = scope
  return {
    available: () => synth.getVoices().some(isRussian),
    speak(text) {
      // Предыдущее чтение прерывается: его speak завершается по onerror
      synth.cancel()
      return new Promise((resolve) => {
        const utterance = new Utterance(text)
        utterance.lang = 'ru-RU'
        utterance.voice = synth.getVoices().find(isRussian) ?? null
        utterance.onend = () => resolve()
        utterance.onerror = () => resolve()
        synth.speak(utterance)
      })
    },
    stop: () => synth.cancel(),
    subscribe(listener) {
      synth.addEventListener('voiceschanged', listener)
      return () => synth.removeEventListener('voiceschanged', listener)
    },
  }
}
