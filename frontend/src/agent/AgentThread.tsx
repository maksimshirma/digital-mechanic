import { Alert, Box, Button, CircularProgress, Paper, Stack, Typography } from '@mui/material'
import { useTranslation } from 'react-i18next'
import { ServiceError } from '../shell/ServiceError.tsx'
import { useDocumentIds } from './documents.ts'
import type { Agent, ChatMessage } from './useAgent.ts'
import { VerdictCard } from './VerdictCard.tsx'

type Props = { agent: Agent }

function StatusLine({ agent }: Props) {
  const { t } = useTranslation()
  const { status } = agent
  const text = status?.tool
    ? t(`agent.tools.${status.tool}`, { defaultValue: t('agent.thinking') })
    : t('agent.thinking')
  return (
    <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center' }} role="status">
      <CircularProgress size={20} />
      <Typography>{text}</Typography>
    </Stack>
  )
}

function Bubble({ message }: { message: ChatMessage }) {
  const mine = message.role === 'user'
  return (
    <Paper
      elevation={0}
      sx={{
        p: 1.5,
        alignSelf: mine ? 'flex-end' : 'flex-start',
        maxWidth: '85%',
        bgcolor: mine ? 'primary.main' : 'background.paper',
        color: mine ? 'primary.contrastText' : 'text.primary',
        overflowWrap: 'anywhere',
      }}
    >
      {message.images && message.images.length > 0 && (
        <Stack direction="row" spacing={1} sx={{ mb: message.text ? 1 : 0 }}>
          {message.images.map((image, index) => (
            <Box key={index} component="img" src={image} alt="" sx={{ width: 64, height: 64, objectFit: 'cover', borderRadius: 1 }} />
          ))}
        </Stack>
      )}
      <Typography sx={{ whiteSpace: 'pre-wrap' }}>{message.text}</Typography>
    </Paper>
  )
}

// Вердикт крупной карточкой, ниже — разговор; последний вердикт всегда вверху
export function AgentThread({ agent }: Props) {
  const { t } = useTranslation()
  const documentIds = useDocumentIds()
  const verdictMessage = [...agent.messages].reverse().find((message) => message.verdict)
  const thread = agent.messages.filter((message) => message !== verdictMessage)

  return (
    <Stack spacing={2}>
      {verdictMessage?.verdict && <VerdictCard verdict={verdictMessage.verdict} documentIds={documentIds} />}
      {thread.map((message) => (
        <Bubble key={message.id} message={message} />
      ))}
      {agent.running && <StatusLine agent={agent} />}
      {agent.failure &&
        (agent.failure.message ? (
          <Alert
            severity="error"
            action={
              <Button color="inherit" size="small" onClick={() => void agent.retry()}>
                {t('common.retry')}
              </Button>
            }
          >
            {agent.failure.message}
          </Alert>
        ) : (
          <ServiceError error={agent.failure.error} onRetry={() => void agent.retry()} />
        ))}
    </Stack>
  )
}
