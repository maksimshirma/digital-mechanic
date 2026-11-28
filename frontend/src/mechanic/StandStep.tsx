import PhotoCameraIcon from '@mui/icons-material/PhotoCamera'
import { Alert, Box, Button, CircularProgress, Stack } from '@mui/material'
import { useEffect, useRef, useState, type ChangeEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { compressImage } from '../photos/compress.ts'
import { ServiceError } from '../shell/ServiceError.tsx'
import { uploadStandPhoto } from './api.ts'
import type { Diagnosis } from './flow.ts'
import type { Setup } from './setup.ts'
import { StepHint } from './StepHint.tsx'

type Props = {
  diagnosis: Diagnosis
  setup: Setup
  onSetup: (setup: Setup) => void
  // Фото подтверждено: дальше шаг записи
  onNext: () => void
}

// Фото стенда под моторным отсеком: снять, проверить, подтвердить; на сервер — только после «Подтвердить»
export function StandStep({ diagnosis, setup, onSetup, onNext }: Props) {
  const { t } = useTranslation()
  const [uploading, setUploading] = useState(false)
  // Снятое, но ещё не подтверждённое фото
  const [pending, setPending] = useState<{ blob: Blob; url: string } | null>(null)
  const pendingUrl = useRef<string | null>(null)
  const [error, setError] = useState<unknown>(null)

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
      onNext()
    } catch (failure) {
      // Остаёмся на превью: ошибка с повтором
      setError(failure)
    } finally {
      setUploading(false)
    }
  }

  const hint = pending ? t('hint.setupPreview') : setup.photo ? t('hint.standDone') : t('hint.setupNoPhoto')

  return (
    <Stack spacing={2}>
      <StepHint>{hint}</StepHint>
      <Alert severity="info">{t('hint.standPlace')}</Alert>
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
      {setup.photo && !pending && (
        <Button variant="contained" size="large" onClick={onNext}>
          {t('setup.next')}
        </Button>
      )}
    </Stack>
  )
}
