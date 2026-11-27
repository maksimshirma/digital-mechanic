import PhotoCameraIcon from '@mui/icons-material/PhotoCamera'
import SearchIcon from '@mui/icons-material/Search'
import {
  Alert,
  Box,
  Button,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  InputAdornment,
  List,
  ListItemButton,
  ListItemText,
  Stack,
  TextField,
} from '@mui/material'
import { useCallback, useState, type ChangeEvent } from 'react'
import { useTranslation } from 'react-i18next'
import type { Vehicle } from '../api/types.ts'
import { compressToDataUrl } from '../photos/compress.ts'
import { ServiceError } from '../shell/ServiceError.tsx'
import {
  createSession,
  fetchVehicles,
  LIMIT_REASON,
  matchesVehicle,
  recognizePlate,
  vehicleTitle,
} from './api.ts'
import type { Diagnosis } from './flow.ts'
import { useMechanic } from './MechanicContext.tsx'
import { StepHint } from './StepHint.tsx'
import { useLoad } from './useLoad.ts'

type Props = { onChosen: (diagnosis: Diagnosis) => void; notice?: string }

type Plate =
  | { status: 'idle' }
  | { status: 'reading' }
  | { status: 'candidate'; plate: string; vehicle: Vehicle }
  | { status: 'fallback'; reason: string; plate: string | null }

export function VehicleStep({ onChosen, notice }: Props) {
  const { t } = useTranslation()
  const { markLimit } = useMechanic()
  const load = useCallback(() => fetchVehicles(), [])
  const { state, retry } = useLoad(load)
  const [query, setQuery] = useState('')
  const [plate, setPlate] = useState<Plate>({ status: 'idle' })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)

  async function choose(vehicle: Vehicle) {
    setBusy(true)
    setError(null)
    try {
      const created = await createSession(vehicle.vehicle_id)
      onChosen({ vehicle: created.vehicle, sessionId: created.session_id })
    } catch (failure) {
      setError(failure)
      setBusy(false)
    }
  }

  async function readPlate(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return
    setError(null)
    setPlate({ status: 'reading' })
    try {
      const reply = await recognizePlate(await compressToDataUrl(file))
      if (reply.status === 'candidate') {
        setPlate({ status: 'candidate', plate: reply.plate, vehicle: reply.vehicle })
        return
      }
      if (reply.reason === LIMIT_REASON) markLimit()
      setPlate({ status: 'fallback', reason: reply.reason, plate: reply.plate })
    } catch (failure) {
      setError(failure)
      setPlate({ status: 'idle' })
    }
  }

  function fallbackText(reason: string, read: string | null): string {
    if (reason === LIMIT_REASON) return t('limit.banner')
    if (reason === 'rejected') return t('vehicle.chooseFromList')
    if (reason === 'not_found' && read) return t('vehicle.plateNotFound', { plate: read })
    return t('vehicle.plateUnread')
  }

  const vehicles = state.status === 'ok' ? state.data.filter((v) => matchesVehicle(v, query)) : []

  return (
    <Stack spacing={2}>
      <StepHint>{t('hint.vehicle')}</StepHint>
      {notice && <Alert severity="success">{notice}</Alert>}
      <Button
        component="label"
        variant="contained"
        size="large"
        startIcon={plate.status === 'reading' ? <CircularProgress size={20} color="inherit" /> : <PhotoCameraIcon />}
        disabled={plate.status === 'reading' || busy}
      >
        {plate.status === 'reading' ? t('vehicle.plateReading') : t('vehicle.platePhoto')}
        <input hidden type="file" accept="image/*" capture="environment" onChange={readPlate} />
      </Button>
      {plate.status === 'fallback' && (
        <Alert severity={plate.reason === LIMIT_REASON ? 'error' : 'info'}>
          {fallbackText(plate.reason, plate.plate)}
        </Alert>
      )}
      {error !== null && <ServiceError error={error} />}
      <TextField
        label={t('vehicle.search')}
        value={query}
        onChange={(event) => setQuery(event.target.value)}
        slotProps={{
          input: {
            startAdornment: (
              <InputAdornment position="start">
                <SearchIcon />
              </InputAdornment>
            ),
          },
        }}
        fullWidth
      />
      {state.status === 'loading' && (
        <Box sx={{ display: 'grid', placeItems: 'center', py: 3 }}>
          <CircularProgress aria-label={t('vehicle.loading')} />
        </Box>
      )}
      {state.status === 'error' && <ServiceError error={state.error} onRetry={retry} />}
      {state.status === 'ok' && vehicles.length === 0 && (
        <Alert severity="info">{t('vehicle.nothingFound')}</Alert>
      )}
      {state.status === 'ok' && vehicles.length > 0 && (
        <List disablePadding sx={{ bgcolor: 'background.paper', borderRadius: 2 }}>
          {vehicles.map((vehicle) => (
            <ListItemButton key={vehicle.vehicle_id} disabled={busy} onClick={() => void choose(vehicle)}>
              <ListItemText
                primary={vehicle.vehicle_id}
                secondary={`${vehicleTitle(vehicle)} · ${vehicle.garage_no}`}
              />
            </ListItemButton>
          ))}
        </List>
      )}
      <Dialog open={plate.status === 'candidate'} onClose={() => setPlate({ status: 'idle' })}>
        {plate.status === 'candidate' && (
          <>
            <DialogTitle>{t('vehicle.confirmTitle')}</DialogTitle>
            <DialogContent>
              {t('vehicle.confirmText', {
                plate: plate.vehicle.vehicle_id,
                title: vehicleTitle(plate.vehicle),
              })}
            </DialogContent>
            <DialogActions>
              <Button onClick={() => setPlate({ status: 'fallback', reason: 'rejected', plate: null })}>
                {t('vehicle.confirmNo')}
              </Button>
              <Button
                variant="contained"
                disabled={busy}
                onClick={() => {
                  const vehicle = plate.vehicle
                  setPlate({ status: 'idle' })
                  void choose(vehicle)
                }}
              >
                {t('vehicle.confirmYes')}
              </Button>
            </DialogActions>
          </>
        )}
      </Dialog>
    </Stack>
  )
}
