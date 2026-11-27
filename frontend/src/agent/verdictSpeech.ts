import type { TFunction } from 'i18next'
import type { Verdict } from './types.ts'

const sentence = (text: string) => text.trim().replace(/[.!?…]+$/, '')

// Что читается у вердикта: вывод, срочность и шаги (ремонт или рекомендации); ссылки «документ, стр.» не читаются
export function verdictSpeech(verdict: Verdict, t: TFunction): string {
  const { code, agent } = verdict
  const parts = [code.headline]
  if (code.kind === 'anomaly' && code.urgency) {
    parts.push(t('verdict.urgency', { value: t(`urgency.${code.urgency}`, { defaultValue: code.urgency }) }))
  }
  if (code.kind === 'insufficient') parts.push(t('verdict.defectRecommendation'))
  const steps = agent.repair ?? agent.recommendations ?? []
  steps.forEach((step, index) => parts.push(`${index + 1}. ${step}`))
  return parts.map(sentence).join('. ') + '.'
}
