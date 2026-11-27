import { Alert } from '@mui/material'
import { useTranslation } from 'react-i18next'
import { useOnline } from '../shell/useOnline.ts'
import type { Step } from './flow.ts'
import { useMechanic } from './MechanicContext.tsx'

const ANALYSIS_STEPS: Step['name'][] = ['setup', 'result']

// Общие состояния над шагом: нет связи — везде, лимит — на шагах анализа после первого ответа об исчерпанном лимите подписки
export function StepBanner({ step }: { step: Step }) {
  const { t } = useTranslation()
  const online = useOnline()
  const { limitReached } = useMechanic()
  if (!online) {
    return (
      <Alert severity="warning" square>
        {t('common.offline')}
      </Alert>
    )
  }
  if (limitReached && ANALYSIS_STEPS.includes(step.name)) {
    return (
      <Alert severity="error" square>
        {t('limit.banner')}
      </Alert>
    )
  }
  return null
}
