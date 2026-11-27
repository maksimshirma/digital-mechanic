import { Alert, AlertTitle, Box, Button, Card, CardContent, CircularProgress, Divider, List, ListItem, Stack, Typography } from '@mui/material'
import { useCallback, useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { useDocumentIds } from '../agent/documents.ts'
import { Sources } from '../agent/Sources.tsx'
import { vehicleTitle } from '../mechanic/api.ts'
import type { Diagnosis } from '../mechanic/flow.ts'
import { StepHint } from '../mechanic/StepHint.tsx'
import { useLoad } from '../mechanic/useLoad.ts'
import { ServiceError } from '../shell/ServiceError.tsx'
import { fetchDraft, sendTicket, type SendResult } from './api.ts'

type Props = { diagnosis: Diagnosis; onCreated: (message: string) => void }

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <Box>
      <Typography variant="caption" color="text.secondary" component="p">
        {label}
      </Typography>
      <Box sx={{ overflowWrap: 'anywhere' }}>{children}</Box>
    </Box>
  )
}

function Lines({ lines, empty }: { lines: string[]; empty: string }) {
  if (lines.length === 0) return <Typography color="text.secondary">{empty}</Typography>
  return (
    <List dense disablePadding sx={{ listStyle: 'decimal', pl: 2.5 }}>
      {lines.map((line, index) => (
        <ListItem key={index} disableGutters sx={{ display: 'list-item' }}>
          {line}
        </ListItem>
      ))}
    </List>
  )
}

// Черновик читается на телефоне; правка — сообщением в чате, второе подтверждение отправляет
export function DraftStep({ diagnosis, onCreated }: Props) {
  const { t } = useTranslation()
  const documentIds = useDocumentIds()
  const load = useCallback(() => fetchDraft(diagnosis.sessionId), [diagnosis.sessionId])
  const { state, retry } = useLoad(load)
  const [sending, setSending] = useState(false)
  const [result, setResult] = useState<SendResult | null>(null)
  const [error, setError] = useState<unknown>(null)

  async function send() {
    setSending(true)
    setError(null)
    try {
      const sent = await sendTicket(diagnosis.sessionId)
      setResult(sent)
      if (sent.status === 'created') onCreated(sent.message || t('ticket.created', { ticket: sent.ticketId }))
    } catch (failure) {
      setError(failure)
    } finally {
      setSending(false)
    }
  }

  if (state.status === 'loading') {
    return (
      <Box sx={{ display: 'grid', placeItems: 'center', py: 3 }}>
        <CircularProgress aria-label={t('ticket.loading')} />
      </Box>
    )
  }
  if (state.status === 'error') return <ServiceError error={state.error} onRetry={retry} />

  const { fields } = state.data
  const references = (fields.references ?? []).map((r) => ({ document: r.manual, page: r.pdf_page }))

  return (
    <Stack spacing={2}>
      <StepHint>{t('hint.draft')}</StepHint>
      {result?.status === 'rejected' && (
        <Alert severity="error">
          <AlertTitle>{t('ticket.rejected')}</AlertTitle>
          <List dense disablePadding sx={{ listStyle: 'disc', pl: 2.5 }}>
            {result.reasons.map((reason) => (
              <ListItem key={reason.code} disableGutters sx={{ display: 'list-item' }}>
                {reason.message}
              </ListItem>
            ))}
          </List>
          {t('ticket.fixInChat')}
        </Alert>
      )}
      {result?.status === 'toir' && (
        <Alert severity="warning">
          <AlertTitle>{t('ticket.draftSaved')}</AlertTitle>
          {result.message}
        </Alert>
      )}
      <Card>
        <CardContent>
          <Stack spacing={1.5} divider={<Divider flexItem />}>
            <Field label={t('ticket.fields.vehicle')}>
              <Typography>
                {diagnosis.vehicle.vehicle_id} · {vehicleTitle(diagnosis.vehicle)}
              </Typography>
            </Field>
            <Field label={t('ticket.fields.diagnosis')}>
              <Typography>{[fields.anomaly_type, fields.conclusion].filter(Boolean).join(' — ')}</Typography>
            </Field>
            <Field label={t('ticket.fields.urgency')}>
              <Typography>
                {fields.urgency ? t(`urgency.${fields.urgency}`, { defaultValue: fields.urgency }) : '—'}
              </Typography>
            </Field>
            <Field label={t('ticket.fields.operations')}>
              <Lines lines={fields.operations ?? []} empty="—" />
            </Field>
            <Field label={t('ticket.fields.parts')}>
              <Lines lines={fields.spare_parts ?? []} empty={t('ticket.noParts')} />
            </Field>
            <Field label={t('ticket.fields.references')}>
              {references.length > 0 ? <Sources sources={references} documentIds={documentIds} /> : '—'}
            </Field>
          </Stack>
        </CardContent>
      </Card>
      {error !== null && <ServiceError error={error} />}
      <Button variant="contained" size="large" disabled={sending} onClick={() => void send()}>
        {result?.status === 'toir' ? t('ticket.retrySend') : t('ticket.confirmSecond')}
      </Button>
    </Stack>
  )
}
