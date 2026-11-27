import { Stack, Tab, Tabs } from '@mui/material'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { AppShell } from '../shell/AppShell.tsx'
import { FleetSection } from './FleetSection.tsx'
import { LibrarySection } from './LibrarySection.tsx'
import { UsagePlate } from './UsagePlate.tsx'
import { UsageSection } from './UsageSection.tsx'
import { useUsage } from './useUsage.ts'

type Props = { onLogout: () => void }

const SECTIONS = ['fleet', 'library', 'usage'] as const
type Section = (typeof SECTIONS)[number]

export function ChiefApp({ onLogout }: Props) {
  const { t } = useTranslation()
  const [section, setSection] = useState<Section>('fleet')
  const { state, retry } = useUsage(section)

  return (
    <AppShell
      title={t('chief.title')}
      onLogout={onLogout}
      maxWidth="lg"
      banner={
        <Stack sx={{ bgcolor: 'background.paper' }}>
          <UsagePlate state={state} onRetry={retry} />
          <Tabs value={section} onChange={(_, value: Section) => setSection(value)} variant="fullWidth">
            {SECTIONS.map((name) => (
              <Tab key={name} value={name} label={t(`chief.sections.${name}`)} />
            ))}
          </Tabs>
        </Stack>
      }
    >
      {section === 'fleet' && <FleetSection />}
      {section === 'usage' && <UsageSection state={state} onRetry={retry} />}
      {section === 'library' && <LibrarySection />}
    </AppShell>
  )
}
