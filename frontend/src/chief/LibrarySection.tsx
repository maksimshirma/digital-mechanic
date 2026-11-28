import { Alert, Box, Button, Chip, IconButton, List, ListItem, ListItemText, Stack, Tab, Tabs, Typography } from '@mui/material'
import CloseIcon from '@mui/icons-material/Close'
import { useCallback, useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { Load } from '../mechanic/useLoad.ts'
import { ServiceError } from '../shell/ServiceError.tsx'
import { Loading } from './Loading.tsx'
import {
  archiveDocument,
  fetchDocuments,
  fetchUpload,
  POLL_MS,
  restoreDocument,
  type LibraryDocument,
  type UploadStatus,
} from './libraryApi.ts'
import { UploadForm } from './UploadForm.tsx'

type Upload = { id: string; title: string; status: UploadStatus['status']; reason: string | null }
type Tab = 'active' | 'archive'

function DocumentRow({ document, onToggle, disabled }: { document: LibraryDocument; onToggle: () => void; disabled: boolean }) {
  const { t } = useTranslation()
  const details = [
    document.engine_models.join(', '),
    document.pages === null ? null : t('chief.library.pages', { count: document.pages }),
  ]
    .filter(Boolean)
    .join(' · ')
  // Статус и кнопка в общем ряду с текстом: абсолютная secondaryAction наезжала на статус
  return (
    <ListItem sx={{ gap: 1 }}>
      <ListItemText primary={document.title} secondary={details} sx={{ flex: 1, minWidth: 0, overflowWrap: 'anywhere' }} />
      <Stack direction="row" spacing={1} sx={{ alignItems: 'center', flexShrink: 0 }}>
        <Chip
          size="small"
          color={document.status === 'ready' ? 'success' : 'default'}
          label={t(`chief.library.status.${document.status}`)}
        />
        <Button size="small" disabled={disabled} onClick={onToggle}>
          {document.archived ? t('chief.library.restore') : t('chief.library.archive')}
        </Button>
      </Stack>
    </ListItem>
  )
}

// Раздел «Библиотека»: документы, загрузка PDF со статусом, архив и возврат из архива
export function LibrarySection() {
  const { t } = useTranslation()
  const [docs, setDocs] = useState<Load<LibraryDocument[]>>({ status: 'loading' })
  const [uploads, setUploads] = useState<Upload[]>([])
  const [tab, setTab] = useState<Tab>('active')
  const [busyId, setBusyId] = useState<string | null>(null)
  const [actionError, setActionError] = useState<unknown>(null)
  const uploadsRef = useRef(uploads)
  useEffect(() => {
    uploadsRef.current = uploads
  }, [uploads])

  const refresh = useCallback(async () => {
    try {
      setDocs({ status: 'ok', data: await fetchDocuments() })
    } catch (error) {
      setDocs({ status: 'error', error })
    }
  }, [])

  useEffect(() => {
    let current = true
    fetchDocuments().then(
      (data) => current && setDocs({ status: 'ok', data }),
      (error: unknown) => current && setDocs({ status: 'error', error }),
    )
    return () => {
      current = false
    }
  }, [])

  const pollUploads = useCallback(async () => {
    const pending = uploadsRef.current.filter((upload) => upload.status === 'processing')
    const updated = await Promise.all(
      pending.map((upload) =>
        fetchUpload(upload.id).then(
          (status): Upload => ({ ...upload, status: status.status, reason: status.reason }),
          () => upload,
        ),
      ),
    )
    setUploads((current) => current.map((upload) => updated.find((item) => item.id === upload.id) ?? upload))
    if (updated.some((upload) => upload.status === 'ready')) await refresh()
  }, [refresh])

  const processing =
    uploads.some((upload) => upload.status === 'processing') ||
    (docs.status === 'ok' && docs.data.some((document) => document.status === 'processing'))

  // Статус индексации: опрос раз в 3 с до «готово» или «ошибка»
  useEffect(() => {
    if (!processing) return
    const timer = setInterval(() => {
      void pollUploads()
      void refresh()
    }, POLL_MS)
    return () => clearInterval(timer)
  }, [processing, pollUploads, refresh])

  async function toggle(document: LibraryDocument) {
    setBusyId(document.id)
    setActionError(null)
    try {
      await (document.archived ? restoreDocument(document.id) : archiveDocument(document.id))
      await refresh()
    } catch (error) {
      setActionError(error)
    } finally {
      setBusyId(null)
    }
  }

  const visible =
    docs.status === 'ok' ? docs.data.filter((document) => document.archived === (tab === 'archive')) : []
  const shownUploads = uploads.filter((upload) => upload.status !== 'ready')

  return (
    <Stack spacing={2}>
      <UploadForm
        onUploaded={(id, title) => {
          setUploads((current) => [{ id, title, status: 'processing', reason: null }, ...current])
          void refresh()
        }}
      />
      {shownUploads.map((upload) => (
        <Alert
          key={upload.id}
          severity={upload.status === 'failed' ? 'error' : 'info'}
          action={
            upload.status === 'failed' && (
              <IconButton
                size="small"
                aria-label={t('chief.library.dismiss')}
                onClick={() => setUploads((current) => current.filter((item) => item.id !== upload.id))}
              >
                <CloseIcon fontSize="small" />
              </IconButton>
            )
          }
        >
          {upload.status === 'failed'
            ? t('chief.library.uploadError', { title: upload.title, reason: upload.reason ?? '' })
            : t('chief.library.uploadProcessing', { title: upload.title })}
        </Alert>
      ))}
      <Tabs value={tab} onChange={(_, value: Tab) => setTab(value)}>
        <Tab value="active" label={t('chief.library.active')} />
        <Tab value="archive" label={t('chief.library.archiveList')} />
      </Tabs>
      {actionError !== null && <ServiceError error={actionError} />}
      {docs.status === 'loading' && <Loading label={t('chief.library.loading')} />}
      {docs.status === 'error' && <ServiceError error={docs.error} onRetry={() => void refresh()} />}
      {docs.status === 'ok' && visible.length === 0 && (
        <Typography color="text.secondary">
          {tab === 'archive' ? t('chief.library.emptyArchive') : t('chief.library.empty')}
        </Typography>
      )}
      {visible.length > 0 && (
        <Box>
          <List disablePadding sx={{ bgcolor: 'background.paper', borderRadius: 2 }}>
            {visible.map((document) => (
              <DocumentRow
                key={document.id}
                document={document}
                disabled={busyId === document.id}
                onToggle={() => void toggle(document)}
              />
            ))}
          </List>
        </Box>
      )}
    </Stack>
  )
}
