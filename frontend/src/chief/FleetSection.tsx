import { Box, Card, CardActionArea, CardContent, Chip, List, ListItemButton, ListItemText, Stack, Typography } from '@mui/material'
import { useCallback, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Loading } from './Loading.tsx'
import { ServiceError } from '../shell/ServiceError.tsx'
import { useLoad } from '../mechanic/useLoad.ts'
import { vehicleTitle } from '../mechanic/api.ts'
import { Back } from './Back.tsx'
import { fetchFleet, GROUPS, type FleetVehicle, type Group } from './api.ts'
import { formatDateTime, GROUP_COLOR } from './groups.ts'
import { SessionCard } from './SessionCard.tsx'
import { VehicleCard } from './VehicleCard.tsx'

// group — фильтр списка по группе; ТС и сессия помнят его, чтобы «Назад» вернул тот же список
type View =
  | { name: 'list'; group: Group | null }
  | { name: 'vehicle'; vehicleId: string; group: Group | null }
  | { name: 'session'; vehicleId: string; sessionId: string; group: Group | null }

type ListProps = {
  group: Group | null
  onGroup: (group: Group | null) => void
  onOpen: (vehicleId: string) => void
}

function FleetList({ group, onGroup, onOpen }: ListProps) {
  const { t } = useTranslation()
  const load = useCallback(() => fetchFleet(), [])
  const { state, retry } = useLoad(load)

  if (state.status === 'loading') return <Loading label={t('chief.fleet.loading')} />
  if (state.status === 'error') return <ServiceError error={state.error} onRetry={retry} />
  const fleet = state.data
  if (fleet.length === 0) return <Typography color="text.secondary">{t('chief.fleet.empty')}</Typography>

  const count = (name: Group) => fleet.filter((item) => item.group === name).length
  const shown = group ? fleet.filter((item) => item.group === group) : fleet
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
      {group && <Back onClick={() => onGroup(null)} />}
      <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: 'repeat(2, 1fr)', md: 'repeat(4, 1fr)' } }}>
        {GROUPS.map((name) => (
          <Card
            key={name}
            data-testid={`group-${name}`}
            variant={name === group ? 'outlined' : 'elevation'}
            sx={name === group ? { borderColor: 'primary.main', borderWidth: 2 } : undefined}
          >
            <CardActionArea
              aria-pressed={name === group}
              onClick={() => onGroup(name === group ? null : name)}
              sx={{ height: '100%' }}
            >
              <CardContent>
                <Typography variant="h4" component="p">
                  {count(name)}
                </Typography>
                <Chip size="small" color={GROUP_COLOR[name]} label={t(`chief.groups.${name}`)} />
              </CardContent>
            </CardActionArea>
          </Card>
        ))}
      </Box>
      <Typography variant="subtitle1" component="h2">
        {group ? t('chief.fleet.filtered', { group: t(`chief.groups.${group}`) }) : t('chief.fleet.priority')}
      </Typography>
      {shown.length === 0 && <Typography color="text.secondary">{t('chief.fleet.emptyGroup')}</Typography>}
      <List disablePadding sx={{ bgcolor: 'background.paper', borderRadius: 2 }}>
        {shown.map((item) => (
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
  const [view, setView] = useState<View>({ name: 'list', group: null })
  const { group } = view

  if (view.name === 'vehicle') {
    return (
      <VehicleCard
        vehicleId={view.vehicleId}
        onBack={() => setView({ name: 'list', group })}
        onOpenSession={(sessionId) => setView({ name: 'session', vehicleId: view.vehicleId, sessionId, group })}
      />
    )
  }
  if (view.name === 'session') {
    return (
      <SessionCard sessionId={view.sessionId} onBack={() => setView({ name: 'vehicle', vehicleId: view.vehicleId, group })} />
    )
  }
  return (
    <FleetList
      group={group}
      onGroup={(next) => setView({ name: 'list', group: next })}
      onOpen={(vehicleId) => setView({ name: 'vehicle', vehicleId, group })}
    />
  )
}
