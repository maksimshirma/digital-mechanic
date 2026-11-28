import FiberManualRecordIcon from '@mui/icons-material/FiberManualRecord'
import { Alert, Box, Button, LinearProgress, Stack, Typography } from '@mui/material'
import { useEffect, useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import type { Diagnosis } from './flow.ts'
import { StepHint } from './StepHint.tsx'
import { RecordingReminder } from './RecordingReminder.tsx'
import { RECORDING_SECONDS, type Setup } from './setup.ts'

type Props = {
  diagnosis: Diagnosis
  setup: Setup
  onSetup: (setup: Setup) => void
  onAnalyse: () => void
  // Выбранная в демо проверка: анализ идёт по ней, заглушка поста не нужна
  demoCheck?: string
  // Выбор записанной проверки в демо-режиме
  demoPicker?: ReactNode
}

// Запись звука: фото стенда уже подтверждено на прошлом шаге
export function SetupStep({ diagnosis, setup, onSetup, onAnalyse, demoCheck, demoPicker }: Props) {
  const { t } = useTranslation()
  const [left, setLeft] = useState<number | null>(null)
  const [reminder, setReminder] = useState(false)
  const checksLeft = diagnosis.vehicle.checks_left !== false || Boolean(demoCheck)

  // Имитация записи: таймер без досрочной остановки, затем доступна отправка на анализ
  useEffect(() => {
    if (left === null) return
    const timer = setTimeout(() => {
      if (left > 1) {
        setLeft(left - 1)
        return
      }
      setLeft(null)
      onSetup({ ...setup, recorded: true })
    }, 1000)
    return () => clearTimeout(timer)
  }, [left, onSetup, setup])

  function startRecording() {
    setReminder(false)
    onSetup({ ...setup, locked: true, recorded: false })
    setLeft(RECORDING_SECONDS)
  }

  const recording = left !== null
  const hint = recording ? t('setup.recording') : setup.recorded ? t('hint.setupRecorded') : t('hint.setupReady')

  return (
    <Stack spacing={2}>
      <StepHint>{hint}</StepHint>
      {setup.photo && (
        <Box component="img" src={setup.photo} alt={t('setup.standAlt')} sx={{ width: '100%', maxHeight: 160, objectFit: 'cover', borderRadius: 2 }} />
      )}
      {demoPicker}
      {recording ? (
        <Stack spacing={1} role="status" aria-label={t('setup.recording')}>
          <Stack direction="row" spacing={1} sx={{ alignItems: 'center', color: 'error.main' }}>
            <FiberManualRecordIcon />
            <Typography>{t('setup.recordingLeft', { seconds: left })}</Typography>
          </Stack>
          <LinearProgress variant="determinate" value={((RECORDING_SECONDS - left) / RECORDING_SECONDS) * 100} />
        </Stack>
      ) : (
        <Button
          variant={setup.recorded ? 'outlined' : 'contained'}
          size="large"
          disabled={!setup.photo}
          onClick={() => setReminder(true)}
        >
          {setup.locked ? t('setup.recordAgain') : t('setup.record')}
        </Button>
      )}
      <RecordingReminder open={reminder} onReady={startRecording} onCancel={() => setReminder(false)} />
      {!checksLeft && <Alert severity="warning">{t('card.noChecks')}</Alert>}
      <Button
        variant={setup.recorded || recording ? 'contained' : 'outlined'}
        size="large"
        disabled={!setup.recorded || recording || !checksLeft}
        onClick={onAnalyse}
      >
        {t('setup.analyse')}
      </Button>
    </Stack>
  )
}
