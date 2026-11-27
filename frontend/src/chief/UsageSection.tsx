import { Card, CardContent, Stack, Typography } from '@mui/material'
import { useTranslation } from 'react-i18next'
import type { Load } from '../mechanic/useLoad.ts'
import { ServiceError } from '../shell/ServiceError.tsx'
import { formatPeriod, formatUsd, type Usage } from './api.ts'

type Props = { state: Load<Usage>; onRetry: () => void }

// Раздел «Расход»: то же, что плашка, подробнее
export function UsageSection({ state, onRetry }: Props) {
  const { t } = useTranslation()
  if (state.status === 'error') return <ServiceError error={state.error} onRetry={onRetry} />
  if (state.status === 'loading') return null
  const usage = state.data
  const rows: [string, string][] = [
    [t('usage.period'), formatPeriod(usage.period_start, usage.period_end)],
    [t('usage.spent'), formatUsd(usage.spent_usd)],
    [t('usage.limit'), formatUsd(usage.limit_usd)],
    [t('usage.cycles'), String(usage.cycles)],
  ]
  return (
    <Card>
      <CardContent>
        <Typography variant="h6" component="h2" gutterBottom>
          {t('usage.title')}
        </Typography>
        <Stack component="dl" spacing={1} sx={{ m: 0 }}>
          {rows.map(([label, value]) => (
            <Stack key={label} direction="row" sx={{ gap: 2, justifyContent: 'space-between' }}>
              <Typography component="dt" color="text.secondary">
                {label}
              </Typography>
              <Typography component="dd" sx={{ m: 0 }}>
                {value}
              </Typography>
            </Stack>
          ))}
        </Stack>
      </CardContent>
    </Card>
  )
}
