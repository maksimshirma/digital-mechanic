import { Alert, Box, Button, Card, CardContent, CircularProgress, List, ListItem, ListItemText, Stack, Typography } from '@mui/material'
import { useCallback, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import type { TFunction } from 'i18next'
import type { HistoryEntry } from '../api/types.ts'
import { ServiceError } from '../shell/ServiceError.tsx'
import { fetchHistory, vehicleTitle } from './api.ts'
import type { Diagnosis } from './flow.ts'
import { StepHint } from './StepHint.tsx'
import { useLoad } from './useLoad.ts'

type Props = { diagnosis: Diagnosis; onStart: () => void; demoActions?: ReactNode }

function entryText(entry: HistoryEntry, t: TFunction) {
  if (entry.kind === 'ticket') return t('card.ticket', { ticket: entry.ticket_id })
  const status = entry.status ? t(`card.status.${entry.status}`, { defaultValue: entry.status }) : ''
  return status
}

export function CardStep({ diagnosis, onStart, demoActions }: Props) {
  const { t } = useTranslation()
  const { vehicle } = diagnosis
  const load = useCallback(() => fetchHistory(vehicle.vehicle_id), [vehicle.vehicle_id])
  const { state, retry } = useLoad(load)

  return (
    <Stack spacing={2}>
      <StepHint>{t('hint.card')}</StepHint>
      <Card>
        <CardContent>
          <Typography variant="h5" component="p">
            {vehicle.vehicle_id}
          </Typography>
          <Typography>{vehicleTitle(vehicle)}</Typography>
          <Typography color="text.secondary">
            {t('card.details', { garage: vehicle.garage_no, engine: vehicle.engine_model })}
          </Typography>
        </CardContent>
      </Card>
      {vehicle.checks_left === false && <Alert severity="warning">{t('card.noChecks')}</Alert>}
      {demoActions}
      <Typography variant="subtitle1" component="h2">
        {t('card.history')}
      </Typography>
      {state.status === 'loading' && (
        <Box sx={{ display: 'grid', placeItems: 'center', py: 2 }}>
          <CircularProgress aria-label={t('card.loading')} />
        </Box>
      )}
      {state.status === 'error' && <ServiceError error={state.error} onRetry={retry} />}
      {state.status === 'ok' && state.data.length === 0 && (
        <Typography color="text.secondary">{t('card.emptyHistory')}</Typography>
      )}
      {state.status === 'ok' && state.data.length > 0 && (
        <List dense disablePadding sx={{ bgcolor: 'background.paper', borderRadius: 2 }}>
          {state.data.map((entry) => (
            <ListItem key={`${entry.kind}-${entry.session_id}-${entry.at}`}>
              <ListItemText
                primary={entryText(entry, t)}
                secondary={new Date(entry.at).toLocaleString('ru-RU', { dateStyle: 'short', timeStyle: 'short' })}
              />
            </ListItem>
          ))}
        </List>
      )}
      <Button variant="contained" size="large" onClick={onStart}>
        {t('card.start')}
      </Button>
    </Stack>
  )
}
