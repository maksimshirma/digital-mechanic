import FiberManualRecordIcon from '@mui/icons-material/FiberManualRecord'
import PhotoCameraIcon from '@mui/icons-material/PhotoCamera'
import { Alert, Box, Button, CircularProgress, LinearProgress, Stack, Typography } from '@mui/material'
import { useEffect, useRef, useState, type ChangeEvent, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { compressImage } from '../photos/compress.ts'
import { ServiceError } from '../shell/ServiceError.tsx'
import { uploadStandPhoto } from './api.ts'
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

export function SetupStep({ diagnosis, setup, onSetup, onAnalyse, demoCheck, demoPicker }: Props) {
  const { t } = useTranslation()
  const [uploading, setUploading] = useState(false)
  // Снятое, но ещё не подтверждённое фото: на сервер уходит только после «Подтвердить»
  const [pending, setPending] = useState<{ blob: Blob; url: string } | null>(null)
  const pendingUrl = useRef<string | null>(null)
  const [error, setError] = useState<unknown>(null)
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

  useEffect(() => () => {
    if (pendingUrl.current) URL.revokeObjectURL(pendingUrl.current)
  }, [])

  async function takePhoto(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return
    setUploading(true)
    setError(null)
    try {
      const blob = await compressImage(file)
      if (pendingUrl.current) URL.revokeObjectURL(pendingUrl.current)
      const url = URL.createObjectURL(blob)
      pendingUrl.current = url
      setPending({ blob, url })
    } catch (failure) {
      setError(failure)
    } finally {
      setUploading(false)
    }
  }

  async function confirmPhoto() {
    if (!pending) return
    setUploading(true)
    setError(null)
    try {
      await uploadStandPhoto(diagnosis.sessionId, pending.blob)
      if (setup.photo) URL.revokeObjectURL(setup.photo)
      pendingUrl.current = null
      setPending(null)
      onSetup({ ...setup, photo: pending.url })
    } catch (failure) {
      // Остаёмся на превью: ошибка с повтором
      setError(failure)
    } finally {
      setUploading(false)
    }
  }

  function startRecording() {
    setReminder(false)
    onSetup({ ...setup, locked: true, recorded: false })
    setLeft(RECORDING_SECONDS)
  }

  const recording = left !== null
  const hint = recording
    ? t('setup.recording')
    : setup.recorded
      ? t('hint.setupRecorded')
      : pending
        ? t('hint.setupPreview')
        : setup.photo
          ? t('hint.setupReady')
          : t('hint.setupNoPhoto')

  return (
    <Stack spacing={2}>
      <StepHint>{hint}</StepHint>
      <Typography variant="subtitle1" component="h2">
        {t('setup.standTitle')}
      </Typography>
      {pending || setup.photo ? (
        <Box component="img" src={pending?.url ?? setup.photo ?? ''} alt={t('setup.standAlt')} sx={{ width: '100%', maxHeight: 240, objectFit: 'cover', borderRadius: 2 }} />
      ) : null}
      {pending && (
        <Button
          variant="contained"
          size="large"
          disabled={uploading}
          startIcon={uploading ? <CircularProgress size={20} color="inherit" /> : undefined}
          onClick={() => void confirmPhoto()}
        >
          {t('setup.confirmPhoto')}
        </Button>
      )}
      {!setup.locked && (
        <Button
          component="label"
          variant={setup.photo || pending ? 'outlined' : 'contained'}
          size="large"
          startIcon={uploading && !pending ? <CircularProgress size={20} color="inherit" /> : <PhotoCameraIcon />}
          disabled={uploading}
        >
          {setup.photo || pending ? t('setup.retake') : t('setup.takePhoto')}
          <input hidden type="file" accept="image/*" capture="environment" onChange={takePhoto} />
        </Button>
      )}
      {error !== null && <ServiceError error={error} onRetry={pending ? () => void confirmPhoto() : undefined} />}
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
          variant={setup.photo && !pending && !setup.recorded ? 'contained' : 'outlined'}
          size="large"
          disabled={!setup.photo || Boolean(pending) || uploading}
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
