import FiberManualRecordIcon from '@mui/icons-material/FiberManualRecord'
import PhotoCameraIcon from '@mui/icons-material/PhotoCamera'
import { Alert, Box, Button, CircularProgress, LinearProgress, Stack, Typography } from '@mui/material'
import { useEffect, useState, type ChangeEvent, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { compressImage } from '../photos/compress.ts'
import { ServiceError } from '../shell/ServiceError.tsx'
import { uploadStandPhoto } from './api.ts'
import type { Diagnosis } from './flow.ts'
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

export function SetupStep({ diagnosis, setup, onSetup, onAnalyse, demoCheck, demoPicker }: Props) {
  const { t } = useTranslation()
  const [uploading, setUploading] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const [left, setLeft] = useState<number | null>(null)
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

  async function takePhoto(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return
    setUploading(true)
    setError(null)
    try {
      const photo = await compressImage(file)
      await uploadStandPhoto(diagnosis.sessionId, photo)
      if (setup.photo) URL.revokeObjectURL(setup.photo)
      onSetup({ ...setup, photo: URL.createObjectURL(photo) })
    } catch (failure) {
      setError(failure)
    } finally {
      setUploading(false)
    }
  }

  function startRecording() {
    onSetup({ ...setup, locked: true, recorded: false })
    setLeft(RECORDING_SECONDS)
  }

  const recording = left !== null

  return (
    <Stack spacing={2}>
      <Typography variant="subtitle1" component="h2">
        {t('setup.standTitle')}
      </Typography>
      {setup.photo ? (
        <Box component="img" src={setup.photo} alt={t('setup.standAlt')} sx={{ width: '100%', maxHeight: 240, objectFit: 'cover', borderRadius: 2 }} />
      ) : (
        <Alert severity="info">{t('setup.standHint')}</Alert>
      )}
      {!setup.locked && (
        <Button
          component="label"
          variant={setup.photo ? 'outlined' : 'contained'}
          size="large"
          startIcon={uploading ? <CircularProgress size={20} color="inherit" /> : <PhotoCameraIcon />}
          disabled={uploading}
        >
          {setup.photo ? t('setup.retake') : t('setup.takePhoto')}
          <input hidden type="file" accept="image/*" capture="environment" onChange={takePhoto} />
        </Button>
      )}
      {error !== null && <ServiceError error={error} />}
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
        <Button variant="contained" size="large" disabled={!setup.photo || uploading} onClick={startRecording}>
          {setup.locked ? t('setup.recordAgain') : t('setup.record')}
        </Button>
      )}
      {!checksLeft && <Alert severity="warning">{t('card.noChecks')}</Alert>}
      <Button
        variant="contained"
        color="secondary"
        size="large"
        disabled={!setup.recorded || recording || !checksLeft}
        onClick={onAnalyse}
      >
        {t('setup.analyse')}
      </Button>
    </Stack>
  )
}
