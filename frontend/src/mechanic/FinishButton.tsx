import { Button, Dialog, DialogActions, DialogContent, DialogTitle } from '@mui/material'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { ServiceError } from '../shell/ServiceError.tsx'
import { completeSession } from './api.ts'

type Props = { sessionId: string; onFinished: () => void }

// «Завершить» без заявки: сессию не вернуть, поэтому с подтверждением
export function FinishButton({ sessionId, onFinished }: Props) {
  const { t } = useTranslation()
  const [open, setOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)

  async function finish() {
    setBusy(true)
    setError(null)
    try {
      await completeSession(sessionId)
      setOpen(false)
      onFinished()
    } catch (failure) {
      setError(failure)
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <Button color="inherit" onClick={() => setOpen(true)}>
        {t('finish.button')}
      </Button>
      <Dialog open={open} onClose={() => setOpen(false)}>
        <DialogTitle>{t('finish.title')}</DialogTitle>
        {error !== null && (
          <DialogContent>
            <ServiceError error={error} />
          </DialogContent>
        )}
        <DialogActions>
          <Button onClick={() => setOpen(false)}>{t('finish.cancel')}</Button>
          <Button variant="contained" disabled={busy} onClick={() => void finish()}>
            {t('finish.confirm')}
          </Button>
        </DialogActions>
      </Dialog>
    </>
  )
}
