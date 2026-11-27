import type { TFunction } from 'i18next'
import type { Verdict } from './types.ts'

const sentence = (text: string) => text.trim().replace(/[.!?…]+$/, '')

// Что читается у вердикта: вывод, риск и шаги; ссылки «документ, стр.» не читаются
export function verdictSpeech(verdict: Verdict, t: TFunction): string {
  const { code, agent } = verdict
  const parts = [code.action]
  if (code.urgency) parts.push(t('verdict.urgency', { value: t(`urgency.${code.urgency}`, { defaultValue: code.urgency }) }))
  agent.checks.forEach((check, index) => parts.push(`${index + 1}. ${check}`))
  return parts.map(sentence).join('. ') + '.'
}
