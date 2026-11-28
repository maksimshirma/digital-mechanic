import { Alert, Box, Button, CircularProgress, Link, Paper, Stack, Typography } from '@mui/material'
import { useTranslation } from 'react-i18next'
import { ServiceError } from '../shell/ServiceError.tsx'
import { figureLink, useDocumentIds } from './documents.ts'
import type { Speaker } from '../voice/speaker.ts'
import { ReadAloudButton } from './ReadAloudButton.tsx'
import type { Figure } from './types.ts'
import type { Agent, ChatMessage } from './useAgent.ts'
import { VerdictCard } from './VerdictCard.tsx'

type Props = { agent: Agent; speaker?: Speaker | null }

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

// Рисунок из руководства: картинка открывается целиком в новой вкладке, подпись со ссылкой на страницу
function FigureView({ figure }: { figure: Figure }) {
  const { t } = useTranslation()
  const label = t('chat.figure', { caption: figure.caption, document: figure.document, page: figure.page })
  const src = figureLink(figure.id)
  return (
    <Box component="figure" sx={{ m: 0 }}>
      <Link href={src} target="_blank" rel="noopener">
        <Box component="img" src={src} alt={figure.caption} sx={{ display: 'block', width: '100%', maxHeight: 320, objectFit: 'contain', bgcolor: 'common.white', borderRadius: 1 }} />
      </Link>
      <Typography component="figcaption" variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
        {label}
      </Typography>
    </Box>
  )
}

function Bubble({ message, speaker, canRead }: { message: ChatMessage; speaker: Speaker | null; canRead: boolean }) {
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
      {message.figures && message.figures.length > 0 && (
        <Stack spacing={1.5} sx={{ mt: 1.5 }}>
          {message.figures.map((figure) => (
            <FigureView key={figure.id} figure={figure} />
          ))}
        </Stack>
      )}
      {!mine && canRead && message.text && (
        <Box sx={{ mt: 1 }}>
          <ReadAloudButton speaker={speaker} text={message.text} />
        </Box>
      )}
    </Paper>
  )
}

// Вердикт крупной карточкой, ниже — разговор; последний вердикт всегда вверху
export function AgentThread({ agent, speaker = null }: Props) {
  const { t } = useTranslation()
  const documentIds = useDocumentIds()
  const verdictMessage = [...agent.messages].reverse().find((message) => message.verdict)
  const thread = agent.messages.filter((message) => message !== verdictMessage)

  return (
    <Stack spacing={2}>
      {verdictMessage?.verdict && <VerdictCard verdict={verdictMessage.verdict} documentIds={documentIds} speaker={speaker} />}
      {thread.map((message, index) => (
        // Ответ читается после окончания потока: пока идёт запрос, последний ответ ещё может дополняться
        <Bubble key={message.id} message={message} speaker={speaker} canRead={!agent.running || index < thread.length - 1} />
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
