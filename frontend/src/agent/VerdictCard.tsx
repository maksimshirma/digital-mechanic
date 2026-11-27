import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import {
  Accordion,
  AccordionDetails,
  AccordionSummary,
  Box,
  Card,
  CardContent,
  List,
  ListItem,
  Stack,
  Typography,
} from '@mui/material'
import { useTranslation } from 'react-i18next'
import type { Speaker } from '../voice/speaker.ts'
import { ReadAloudButton } from './ReadAloudButton.tsx'
import { Sources } from './Sources.tsx'
import type { Verdict, VerdictStatus } from './types.ts'
import { verdictSpeech } from './verdictSpeech.ts'

const COLORS: Record<VerdictStatus, string> = {
  green: 'success.main',
  yellow: 'warning.main',
  red: 'error.main',
  gray: 'grey.600',
}

type Block = 'checks' | 'sources' | 'observations' | 'hypotheses' | 'repair' | 'limitations'

// «Проверки» и «Источники» раскрыты: механику прежде всего нужны шаги и ссылки
const BLOCKS: { name: Block; open: boolean }[] = [
  { name: 'checks', open: true },
  { name: 'sources', open: true },
  { name: 'observations', open: false },
  { name: 'hypotheses', open: false },
  { name: 'repair', open: false },
  { name: 'limitations', open: false },
]

type Props = { verdict: Verdict; documentIds: Map<string, string>; speaker?: Speaker | null }

export function VerdictCard({ verdict, documentIds, speaker = null }: Props) {
  const { t } = useTranslation()
  const { code, agent } = verdict

  return (
    <Stack spacing={1}>
      <Card
        data-status={code.status}
        sx={{ bgcolor: COLORS[code.status], color: 'common.white' }}
        role="region"
        aria-label={t('verdict.title')}
      >
        <CardContent>
          <Typography variant="overline" component="p">
            {t(`verdict.status.${code.status}`)}
          </Typography>
          <Typography variant="h6" component="p" sx={{ fontWeight: 700 }}>
            {code.action}
          </Typography>
          {code.urgency && (
            <Typography>{t('verdict.urgency', { value: t(`urgency.${code.urgency}`, { defaultValue: code.urgency }) })}</Typography>
          )}
        </CardContent>
      </Card>
      <ReadAloudButton speaker={speaker} text={verdictSpeech(verdict, t)} />
      <Box>
        {BLOCKS.filter(({ name }) => (name === 'sources' ? agent.sources.length : agent[name].length) > 0).map(
          ({ name, open }) => (
            <Accordion key={name} defaultExpanded={open} disableGutters>
              <AccordionSummary expandIcon={<ExpandMoreIcon />}>
                <Typography sx={{ fontWeight: 600 }}>{t(`verdict.blocks.${name}`)}</Typography>
              </AccordionSummary>
              <AccordionDetails>
                {name === 'sources' ? (
                  <Sources sources={agent.sources} documentIds={documentIds} />
                ) : (
                  <List dense disablePadding sx={{ listStyle: 'decimal', pl: 2.5 }}>
                    {agent[name].map((line, index) => (
                      <ListItem key={index} disableGutters sx={{ display: 'list-item' }}>
                        {line}
                      </ListItem>
                    ))}
                  </List>
                )}
              </AccordionDetails>
            </Accordion>
          ),
        )}
      </Box>
    </Stack>
  )
}
