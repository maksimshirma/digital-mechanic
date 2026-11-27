export const RECORDING_SECONDS = 5

// Состояние подготовки живёт в сессии: «Назад» и «Записать снова» его не теряют
export type Setup = {
  photo: string | null
  // Запись начиналась: фото стенда больше не меняется
  locked: boolean
  recorded: boolean
}

export const EMPTY_SETUP: Setup = { photo: null, locked: false, recorded: false }
