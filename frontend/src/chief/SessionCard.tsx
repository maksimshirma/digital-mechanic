import { Card, CardContent, Chip, Stack, Typography } from '@mui/material'
import { useCallback } from 'react'
import { useTranslation } from 'react-i18next'
import { JournalFeed } from '../journal/JournalFeed.tsx'
import { useLoad } from '../mechanic/useLoad.ts'
import { ServiceError } from '../shell/ServiceError.tsx'
import { fetchSessionSummary, formatUsd, type SessionSummary } from './api.ts'
import { Back } from './Back.tsx'
import { Loading } from './Loading.tsx'

type Props = { sessionId: string; onBack: () => void }

const STATUS_COLOR = { green: 'success', yellow: 'warning', red: 'error', gray: 'default' } as const

function Summary({ summary }: { summary: SessionSummary }) {
  const { t } = useTranslation()
  const { verdict, ticket } = summary
  return (
    <Card>
      <CardContent>
        <Stack spacing={1}>
          {verdict ? (
            <>
              <Typography variant="subtitle2">{t('chief.session.verdict')}</Typography>
              <Stack direction="row" spacing={1} sx={{ alignItems: 'center', flexWrap: 'wrap' }}>
                <Chip size="small" color={STATUS_COLOR[verdict.status]} label={t(`chief.session.status.${verdict.status}`)} />
                {verdict.action && <Typography>{verdict.action}</Typography>}
              </Stack>
              <Typography color="text.secondary">
                {t('chief.session.scenario')}: {summary.scenario}
                {summary.urgency && ` · ${t('chief.session.urgency')}: ${t(`urgency.${summary.urgency}`)}`}
              </Typography>
            </>
          ) : (
            <Typography color="text.secondary">{t('chief.session.noVerdict')}</Typography>
          )}
          <Typography>
            {ticket
              ? `${t('chief.session.ticket')}: ${ticket.ticket_id}`
              : t('chief.session.noTicket')}
          </Typography>
          <Typography>
            {t('chief.session.cost')}: {formatUsd(summary.cost_usd, 4)}
          </Typography>
        </Stack>
      </CardContent>
    </Card>
  )
}

// Карточка сессии: вердикт кода, заявка, стоимость и лента шагов агента
export function SessionCard({ sessionId, onBack }: Props) {
  const { t } = useTranslation()
  const load = useCallback(() => fetchSessionSummary(sessionId), [sessionId])
  const { state, retry } = useLoad(load)

  return (
    <Stack spacing={2}>
      <Back onClick={onBack} />
      <Typography variant="h6" component="h2">
        {t('chief.session.title', { id: sessionId })}
      </Typography>
      {state.status === 'loading' && <Loading label={t('chief.session.loading')} />}
      {state.status === 'error' && <ServiceError error={state.error} onRetry={retry} />}
      {state.status === 'ok' && <Summary summary={state.data} />}
      <Typography variant="subtitle1" component="h3">
        {t('chief.session.journal')}
      </Typography>
      <JournalFeed sessionId={sessionId} />
    </Stack>
  )
}
