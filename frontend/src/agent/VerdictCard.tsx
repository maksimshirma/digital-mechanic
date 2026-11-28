import { Box, Card, CardContent, List, ListItem, Stack, Typography } from '@mui/material'
import { useTranslation } from 'react-i18next'
import type { Speaker } from '../voice/speaker.ts'
import { ReadAloudButton } from './ReadAloudButton.tsx'
import { Sources } from './Sources.tsx'
import type { Verdict, VerdictFields, VerdictKind, VerdictStatus } from './types.ts'
import { verdictSpeech } from './verdictSpeech.ts'

const COLORS: Record<VerdictStatus, string> = {
  green: 'success.main',
  yellow: 'warning.main',
  red: 'error.main',
  gray: 'grey.600',
}

type TextField = Exclude<keyof VerdictFields, 'sources'>
type Field = TextField | 'sources'

// Поля каждого вида всегда идут подряд в одном порядке: механику не нужно привыкать заново
const FIELDS: Record<VerdictKind, Field[]> = {
  normal: ['recommendations', 'limitations', 'sources'],
  anomaly: ['signs', 'causes', 'risks', 'usage', 'repair', 'limitations', 'sources'],
  insufficient: ['limitations'],
  failed: [],
}

type Props = { verdict: Verdict; documentIds: Map<string, string>; speaker?: Speaker | null }

export function VerdictCard({ verdict, documentIds, speaker = null }: Props) {
  const { t } = useTranslation()
  const { code, agent } = verdict

  return (
    <Stack spacing={1.5}>
      <Card
        data-status={code.status}
        data-kind={code.kind}
        sx={{ bgcolor: COLORS[code.status], color: 'common.white' }}
        role="region"
        aria-label={t('verdict.title')}
      >
        <CardContent>
          <Typography variant="overline" component="p">
            {t(`verdict.status.${code.status}`)}
          </Typography>
          <Typography variant="h6" component="p" sx={{ fontWeight: 700 }}>
            {code.headline}
          </Typography>
          {code.confidence !== null && <Typography>{t('verdict.confidence', { value: code.confidence })}</Typography>}
          {code.low_confidence && <Typography>{t('verdict.lowConfidence')}</Typography>}
          {code.kind === 'anomaly' && code.urgency && (
            <Typography>{t('verdict.urgency', { value: t(`urgency.${code.urgency}`, { defaultValue: code.urgency }) })}</Typography>
          )}
        </CardContent>
      </Card>
      <ReadAloudButton speaker={speaker} text={verdictSpeech(verdict, t)} />
      {code.kind === 'insufficient' && code.title && (
        <Section title={t('verdict.fields.kind')}>
          <Typography>{code.title}</Typography>
        </Section>
      )}
      {code.kind === 'insufficient' && code.description && (
        <Section title={t('verdict.fields.signs')}>
          <Typography>{code.description}</Typography>
        </Section>
      )}
      {code.kind === 'insufficient' && (
        <Section title={t('verdict.fields.recommendation')}>
          <Typography>{t('verdict.defectRecommendation')}</Typography>
        </Section>
      )}
      {FIELDS[code.kind].map((name) =>
        name === 'sources' ? (
          agent.sources && agent.sources.length > 0 && (
            <Section key={name} title={t('verdict.fields.sources')}>
              <Sources sources={agent.sources} documentIds={documentIds} />
            </Section>
          )
        ) : (
          <Section key={name} title={t(`verdict.fields.${name}`)}>
            <List dense disablePadding sx={{ listStyle: 'decimal', pl: 2.5 }}>
              {(agent[name] ?? []).map((line, index) => (
                <ListItem key={index} disableGutters sx={{ display: 'list-item' }}>
                  {line}
                </ListItem>
              ))}
            </List>
          </Section>
        ),
      )}
    </Stack>
  )
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <Box>
      <Typography component="h3" sx={{ fontWeight: 600 }}>
        {title}
      </Typography>
      {children}
    </Box>
  )
}
