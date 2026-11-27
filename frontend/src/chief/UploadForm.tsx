import { Alert, Button, Card, CardContent, MenuItem, Stack, TextField, Typography } from '@mui/material'
import { useEffect, useState, type ChangeEvent, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { ApiError } from '../api/client.ts'
import { ServiceError } from '../shell/ServiceError.tsx'
import { fetchEngineModels, uploadDocument } from './libraryApi.ts'

type Props = { onUploaded: (id: string, title: string) => void }

// Загрузка PDF: файл, название и модели двигателей; индексация идёт в фоне
export function UploadForm({ onUploaded }: Props) {
  const { t } = useTranslation()
  const [models, setModels] = useState<string[]>([])
  const [modelsError, setModelsError] = useState<unknown>(null)
  const [file, setFile] = useState<File | null>(null)
  const [title, setTitle] = useState('')
  const [chosen, setChosen] = useState<string[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)

  useEffect(() => {
    let current = true
    fetchEngineModels().then(
      (list) => current && setModels(list),
      (failure: unknown) => current && setModelsError(failure),
    )
    return () => {
      current = false
    }
  }, [])

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!file) return
    setBusy(true)
    setError(null)
    try {
      const created = await uploadDocument(file, title, chosen)
      onUploaded(created.id, title)
      setFile(null)
      setTitle('')
      setChosen([])
    } catch (failure) {
      setError(failure)
    } finally {
      setBusy(false)
    }
  }

  const ready = file !== null && title.trim() !== '' && chosen.length > 0

  return (
    <Card>
      <CardContent>
        <Stack component="form" spacing={2} onSubmit={submit}>
          <Typography variant="subtitle1" component="h2">
            {t('chief.library.upload')}
          </Typography>
          <Button component="label" variant="outlined">
            {file ? file.name : t('chief.library.chooseFile')}
            <input
              hidden
              type="file"
              accept="application/pdf,.pdf"
              aria-label={t('chief.library.file')}
              onChange={(event: ChangeEvent<HTMLInputElement>) => setFile(event.target.files?.[0] ?? null)}
            />
          </Button>
          <TextField
            label={t('chief.library.title')}
            value={title}
            onChange={(event) => setTitle(event.target.value)}
          />
          <TextField
            select
            label={t('chief.library.engines')}
            value={chosen}
            onChange={(event) => setChosen(typeof event.target.value === 'string' ? [event.target.value] : event.target.value)}
            slotProps={{ select: { multiple: true } }}
          >
            {models.map((model) => (
              <MenuItem key={model} value={model}>
                {model}
              </MenuItem>
            ))}
          </TextField>
          {modelsError !== null && <ServiceError error={modelsError} />}
          {error !== null && (
            <Alert severity="error">
              {error instanceof ApiError && error.kind === 'http' && error.message
                ? error.message
                : t('chief.library.uploadFailed')}
            </Alert>
          )}
          <Button type="submit" variant="contained" disabled={!ready || busy}>
            {t('chief.library.submit')}
          </Button>
        </Stack>
      </CardContent>
    </Card>
  )
}
