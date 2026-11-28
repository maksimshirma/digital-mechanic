import AssignmentIcon from '@mui/icons-material/Assignment'
import DirectionsCarIcon from '@mui/icons-material/DirectionsCar'
import FactCheckIcon from '@mui/icons-material/FactCheck'
import MicIcon from '@mui/icons-material/Mic'
import PhotoCameraIcon from '@mui/icons-material/PhotoCamera'
import SchoolIcon from '@mui/icons-material/School'
import { Box, Button, Dialog, Stack, Typography } from '@mui/material'
import { useState, type ElementType } from 'react'
import { useTranslation } from 'react-i18next'

type Props = { open: boolean; onClose: () => void }

// Экраны тура: выбор ТС, фото стенда, запись, вердикт, заявка
const SCREENS: { key: string; Icon: ElementType }[] = [
  { key: 'vehicle', Icon: DirectionsCarIcon },
  { key: 'stand', Icon: PhotoCameraIcon },
  { key: 'record', Icon: MicIcon },
  { key: 'verdict', Icon: FactCheckIcon },
  { key: 'ticket', Icon: AssignmentIcon },
]

// Сначала предложение пройти обучение, затем карусель статичных экранов: иконка, одна фраза, «Далее»;
// пропустить можно на любом
export function OnboardingTour({ open, onClose }: Props) {
  const { t } = useTranslation()
  // null — экран-приглашение перед каруселью
  const [index, setIndex] = useState<number | null>(null)

  function close() {
    setIndex(null)
    onClose()
  }

  if (index === null) {
    return (
      <Dialog open={open} fullScreen aria-label={t('tour.title')}>
        <Stack sx={{ minHeight: '100dvh', p: 2 }} spacing={2}>
          <Stack spacing={3} sx={{ flex: 1, alignItems: 'center', justifyContent: 'center', textAlign: 'center' }}>
            <Box component={SchoolIcon} aria-hidden sx={{ fontSize: 120, color: 'primary.main' }} />
            <Typography variant="h4" component="h2">
              {t('tour.intro')}
            </Typography>
            <Typography variant="h6" component="p" color="text.secondary">
              {t('tour.introText')}
            </Typography>
          </Stack>
          <Button variant="contained" size="large" onClick={() => setIndex(0)}>
            {t('tour.start')}
          </Button>
          <Button color="inherit" onClick={close}>
            {t('tour.skip')}
          </Button>
        </Stack>
      </Dialog>
    )
  }

  const { key, Icon } = SCREENS[index]
  const last = index === SCREENS.length - 1
  return (
    <Dialog open={open} fullScreen aria-label={t('tour.title')}>
      <Stack sx={{ minHeight: '100dvh', p: 2 }} spacing={2}>
        <Typography color="text.secondary" sx={{ textAlign: 'center' }}>
          {t('tour.progress', { current: index + 1, total: SCREENS.length })}
        </Typography>
        <Stack spacing={3} sx={{ flex: 1, alignItems: 'center', justifyContent: 'center', textAlign: 'center' }}>
          <Box component={Icon} aria-hidden sx={{ fontSize: 120, color: 'primary.main' }} />
          <Typography variant="h5" component="p">
            {t(`tour.screens.${key}`)}
          </Typography>
        </Stack>
        <Button variant="contained" size="large" onClick={() => (last ? close() : setIndex(index + 1))}>
          {last ? t('tour.start') : t('tour.next')}
        </Button>
        {index > 0 && <Button onClick={() => setIndex(index - 1)}>{t('tour.back')}</Button>}
        <Button color="inherit" onClick={close}>
          {t('tour.skip')}
        </Button>
      </Stack>
    </Dialog>
  )
}
