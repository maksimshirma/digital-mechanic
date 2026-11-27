import { Alert, Button } from '@mui/material'
import { useTranslation } from 'react-i18next'
import { ApiError } from '../api/client.ts'

type Props = { error: unknown; onRetry?: () => void }

// Ошибка запроса на любом шаге: нет связи, сервис недоступен или текст ответа сервера
export function ServiceError({ error, onRetry }: Props) {
  const { t } = useTranslation()
  let text = t('common.unavailable')
  if (error instanceof ApiError) {
    if (error.kind === 'network') text = t('common.offline')
    else if (error.kind === 'http' && error.message) text = error.message
  }
  return (
    <Alert
      severity="error"
      action={
        onRetry && (
          <Button color="inherit" size="small" onClick={onRetry}>
            {t('common.retry')}
          </Button>
        )
      }
    >
      {text}
    </Alert>
  )
}
