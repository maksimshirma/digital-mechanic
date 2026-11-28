import type { Vehicle } from '../api/types.ts'

// Диагностика живёт во вкладке: ТС и сессия; шаги линейные, без URL
export type Diagnosis = { vehicle: Vehicle; sessionId: string }

export type Step =
  // notice — итог прошлой диагностики (заявка создана)
  | { name: 'vehicle'; notice?: string }
  | { name: 'card'; diagnosis: Diagnosis }
  // Фото стенда, затем запись на отдельном шаге
  | { name: 'stand'; diagnosis: Diagnosis }
  | { name: 'setup'; diagnosis: Diagnosis }
  | { name: 'result'; diagnosis: Diagnosis }
  | { name: 'draft'; diagnosis: Diagnosis }

export const START: Step = { name: 'vehicle' }

const PREVIOUS: Record<Exclude<Step['name'], 'vehicle'>, Step['name']> = {
  card: 'vehicle',
  stand: 'card',
  setup: 'stand',
  result: 'setup',
  draft: 'result',
}

// «Назад» внутри приложения: на шаг раньше, сессия при этом не меняется
export function previous(step: Step): Step | null {
  if (step.name === 'vehicle') return null
  const name = PREVIOUS[step.name]
  return name === 'vehicle' ? START : ({ name, diagnosis: step.diagnosis } as Step)
}

export function diagnosisOf(step: Step): Diagnosis | null {
  return step.name === 'vehicle' ? null : step.diagnosis
}
