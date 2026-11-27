import { Alert, AlertTitle, Button, List, ListItem, Stack } from '@mui/material'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { TicketOffer as Offer } from '../agent/types.ts'
import { ServiceError } from '../shell/ServiceError.tsx'
import { confirmDraft } from './api.ts'

type Props = {
  offer: Offer
  sessionId: string
  busy: boolean
  onConfirmed: () => void
  onRebuild: () => void
}

// Предложение заявки из вердикта: первое подтверждение показывает черновик
export function TicketOffer({ offer, sessionId, busy, onConfirmed, onRebuild }: Props) {
  const { t } = useTranslation()
  const [confirming, setConfirming] = useState(false)
  const [error, setError] = useState<unknown>(null)

  async function confirm() {
    setConfirming(true)
    setError(null)
    try {
      await confirmDraft(sessionId)
      onConfirmed()
    } catch (failure) {
      setError(failure)
    } finally {
      setConfirming(false)
    }
  }

  return (
    <Stack spacing={1.5}>
      <Alert severity={offer.warning ? 'warning' : 'info'}>
        <AlertTitle>{offer.message ?? t('ticket.offer')}</AlertTitle>
        {offer.warning}
        {offer.checks.length > 0 && (
          <List dense disablePadding sx={{ listStyle: 'decimal', pl: 2.5 }}>
            {offer.checks.map((check, index) => (
              <ListItem key={index} disableGutters sx={{ display: 'list-item' }}>
                {check}
              </ListItem>
            ))}
          </List>
        )}
      </Alert>
      {offer.draft_ready ? (
        <Button variant="contained" size="large" disabled={busy || confirming} onClick={() => void confirm()}>
          {t('ticket.confirmFirst')}
        </Button>
      ) : (
        <>
          <Alert severity="warning">{t('ticket.notReady')}</Alert>
          <Button variant="contained" size="large" disabled={busy} onClick={onRebuild}>
            {t('ticket.rebuild')}
          </Button>
        </>
      )}
      {error !== null && <ServiceError error={error} />}
    </Stack>
  )
}
