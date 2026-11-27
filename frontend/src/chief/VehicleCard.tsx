import { Card, CardContent, Chip, List, ListItemButton, ListItemText, Stack, Typography } from '@mui/material'
import { useCallback } from 'react'
import { useTranslation } from 'react-i18next'
import type { TFunction } from 'i18next'
import type { HistoryEntry } from '../api/types.ts'
import { vehicleTitle } from '../mechanic/api.ts'
import { useLoad } from '../mechanic/useLoad.ts'
import { ServiceError } from '../shell/ServiceError.tsx'
import { fetchVehicleCard } from './api.ts'
import { Back } from './Back.tsx'
import { formatDateTime, GROUP_COLOR } from './groups.ts'
import { Loading } from './Loading.tsx'
import { ScoreChart } from './ScoreChart.tsx'

type Props = { vehicleId: string; onBack: () => void; onOpenSession: (sessionId: string) => void }

function entryText(entry: HistoryEntry, t: TFunction): string {
  if (entry.kind === 'ticket') return t('card.ticket', { ticket: entry.ticket_id })
  const status = entry.status ? t(`card.status.${entry.status}`, { defaultValue: entry.status }) : ''
  return entry.scenario ? `${status} · ${entry.scenario}` : status
}

// Карточка ТС главного механика: группа, история проверок и заявок, график score
export function VehicleCard({ vehicleId, onBack, onOpenSession }: Props) {
  const { t } = useTranslation()
  const load = useCallback(() => fetchVehicleCard(vehicleId), [vehicleId])
  const { state, retry } = useLoad(load)

  return (
    <Stack spacing={2}>
      <Back onClick={onBack} />
      {state.status === 'loading' && <Loading label={t('chief.vehicle.loading')} />}
      {state.status === 'error' && <ServiceError error={state.error} onRetry={retry} />}
      {state.status === 'ok' && (
        <>
          <Card>
            <CardContent>
              <Typography variant="h5" component="h2">
                {state.data.vehicle.vehicle_id}
              </Typography>
              <Typography>{vehicleTitle(state.data.vehicle)}</Typography>
              <Typography color="text.secondary" gutterBottom>
                {t('card.details', { garage: state.data.vehicle.garage_no, engine: state.data.vehicle.engine_model })}
              </Typography>
              <Chip size="small" color={GROUP_COLOR[state.data.group]} label={t(`chief.groups.${state.data.group}`)} />
            </CardContent>
          </Card>
          <Typography variant="subtitle1" component="h3">
            {t('chief.vehicle.chart')}
          </Typography>
          <ScoreChart points={state.data.scores} />
          <Typography variant="subtitle1" component="h3">
            {t('chief.vehicle.history')}
          </Typography>
          {state.data.history.length === 0 ? (
            <Typography color="text.secondary">{t('chief.vehicle.emptyHistory')}</Typography>
          ) : (
            <List dense disablePadding sx={{ bgcolor: 'background.paper', borderRadius: 2 }}>
              {state.data.history.map((entry) => (
                <ListItemButton
                  key={`${entry.kind}-${entry.session_id}-${entry.at}`}
                  onClick={() => onOpenSession(entry.session_id)}
                >
                  <ListItemText
                    primary={entryText(entry, t)}
                    secondary={`${formatDateTime(entry.at)} · ${entry.session_id}`}
                  />
                </ListItemButton>
              ))}
            </List>
          )}
        </>
      )}
    </Stack>
  )
}
