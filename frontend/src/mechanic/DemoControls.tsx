import { Alert, Button, FormControl, InputLabel, MenuItem, Select } from '@mui/material'
import { useCallback, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { ServiceError } from '../shell/ServiceError.tsx'
import { fetchDemoChecks, resetProgress } from './demo.ts'
import { useLoad } from './useLoad.ts'

type PickerProps = { vehicleId: string; value: string; onChange: (sessionId: string) => void }

// Демо: любая записанная проверка ТС, включая импортированные; пусто — выдаёт заглушка поста
export function DemoCheckPicker({ vehicleId, value, onChange }: PickerProps) {
  const { t } = useTranslation()
  const load = useCallback(() => fetchDemoChecks(vehicleId), [vehicleId])
  const { state, retry } = useLoad(load)
  if (state.status === 'error') return <ServiceError error={state.error} onRetry={retry} />
  const options = state.status === 'ok' ? state.data : []
  return (
    <FormControl fullWidth>
      <InputLabel id="demo-check-label">{t('demo.check')}</InputLabel>
      <Select
        labelId="demo-check-label"
        label={t('demo.check')}
        value={value}
        onChange={(event) => onChange(event.target.value)}
      >
        <MenuItem value="">{t('demo.fromPost')}</MenuItem>
        {options.map((option) => (
          <MenuItem key={option.session_id} value={option.session_id}>
            {option.label}
          </MenuItem>
        ))}
      </Select>
    </FormControl>
  )
}

type ResetProps = { vehicleId: string; onReset: () => void }

export function ResetProgressButton({ vehicleId, onReset }: ResetProps) {
  const { t } = useTranslation()
  const [busy, setBusy] = useState(false)
  const [done, setDone] = useState(false)
  const [error, setError] = useState<unknown>(null)

  async function reset() {
    setBusy(true)
    setError(null)
    try {
      await resetProgress(vehicleId)
      setDone(true)
      onReset()
    } catch (failure) {
      setError(failure)
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <Button variant="outlined" onClick={() => void reset()} disabled={busy}>
        {t('demo.reset')}
      </Button>
      {done && <Alert severity="success">{t('demo.resetDone')}</Alert>}
      {error !== null && <ServiceError error={error} />}
    </>
  )
}
