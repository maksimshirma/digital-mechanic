import { Box, Card, CardContent, Chip, List, ListItemButton, ListItemText, Stack, Typography } from '@mui/material'
import { useCallback, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Loading } from './Loading.tsx'
import { ServiceError } from '../shell/ServiceError.tsx'
import { useLoad } from '../mechanic/useLoad.ts'
import { vehicleTitle } from '../mechanic/api.ts'
import { fetchFleet, GROUPS, type FleetVehicle } from './api.ts'
import { formatDateTime, GROUP_COLOR } from './groups.ts'
import { SessionCard } from './SessionCard.tsx'
import { VehicleCard } from './VehicleCard.tsx'

type View = { name: 'list' } | { name: 'vehicle'; vehicleId: string } | { name: 'session'; vehicleId: string; sessionId: string }

function FleetList({ onOpen }: { onOpen: (vehicleId: string) => void }) {
  const { t } = useTranslation()
  const load = useCallback(() => fetchFleet(), [])
  const { state, retry } = useLoad(load)

  if (state.status === 'loading') return <Loading label={t('chief.fleet.loading')} />
  if (state.status === 'error') return <ServiceError error={state.error} onRetry={retry} />
  const fleet = state.data
  if (fleet.length === 0) return <Typography color="text.secondary">{t('chief.fleet.empty')}</Typography>

  const count = (group: string) => fleet.filter((item) => item.group === group).length
  const line = (item: FleetVehicle) =>
    [
      item.last_checked_at
        ? `${t('chief.fleet.lastCheck')}: ${formatDateTime(item.last_checked_at)}`
        : t('chief.fleet.noChecks'),
      t('chief.fleet.defects', { count: item.defects }),
      item.urgency && t(`urgency.${item.urgency}`),
      item.notify_chief && t('chief.fleet.notify'),
    ]
      .filter(Boolean)
      .join(' · ')

  return (
    <Stack spacing={2}>
      <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: 'repeat(2, 1fr)', md: 'repeat(4, 1fr)' } }}>
        {GROUPS.map((group) => (
          <Card key={group} data-testid={`group-${group}`}>
            <CardContent>
              <Typography variant="h4" component="p">
                {count(group)}
              </Typography>
              <Chip size="small" color={GROUP_COLOR[group]} label={t(`chief.groups.${group}`)} />
            </CardContent>
          </Card>
        ))}
      </Box>
      <Typography variant="subtitle1" component="h2">
        {t('chief.fleet.priority')}
      </Typography>
      <List disablePadding sx={{ bgcolor: 'background.paper', borderRadius: 2 }}>
        {fleet.map((item) => (
          <ListItemButton key={item.vehicle_id} onClick={() => onOpen(item.vehicle_id)}>
            <ListItemText
              primary={`${item.vehicle_id} · ${vehicleTitle(item)}`}
              secondary={line(item)}
              slotProps={{ secondary: { sx: { overflowWrap: 'anywhere' } } }}
            />
            <Chip size="small" color={GROUP_COLOR[item.group]} label={t(`chief.groups.${item.group}`)} />
          </ListItemButton>
        ))}
      </List>
    </Stack>
  )
}

// Раздел «Парк»: группы и приоритетный список; ТС и сессия открываются отсюда
export function FleetSection() {
  const [view, setView] = useState<View>({ name: 'list' })

  if (view.name === 'vehicle') {
    return (
      <VehicleCard
        vehicleId={view.vehicleId}
        onBack={() => setView({ name: 'list' })}
        onOpenSession={(sessionId) => setView({ name: 'session', vehicleId: view.vehicleId, sessionId })}
      />
    )
  }
  if (view.name === 'session') {
    return <SessionCard sessionId={view.sessionId} onBack={() => setView({ name: 'vehicle', vehicleId: view.vehicleId })} />
  }
  return <FleetList onOpen={(vehicleId) => setView({ name: 'vehicle', vehicleId })} />
}
