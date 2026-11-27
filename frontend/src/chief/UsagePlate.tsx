import { Alert, LinearProgress } from '@mui/material'
import { useTranslation } from 'react-i18next'
import type { Load } from '../mechanic/useLoad.ts'
import { ServiceError } from '../shell/ServiceError.tsx'
import { formatUsd, type Usage } from './api.ts'

type Props = { state: Load<Usage>; onRetry: () => void }

// Плашка расхода на всех разделах: «израсходовано X из Y за период», предупреждение на 80%
export function UsagePlate({ state, onRetry }: Props) {
  const { t } = useTranslation()
  if (state.status === 'loading') return <LinearProgress aria-label={t('usage.loading')} />
  if (state.status === 'error') return <ServiceError error={state.error} onRetry={onRetry} />
  const usage = state.data
  const exceeded = usage.share >= 1
  return (
    <Alert severity={exceeded ? 'error' : usage.warning ? 'warning' : 'info'} icon={false} sx={{ borderRadius: 0 }}>
      {t('usage.plate', { spent: formatUsd(usage.spent_usd), limit: formatUsd(usage.limit_usd) })}
      {usage.warning && (
        <strong style={{ display: 'block' }}>
          {exceeded ? t('usage.exceeded') : t('usage.warning', { percent: Math.round(usage.share * 100) })}
        </strong>
      )}
    </Alert>
  )
}
