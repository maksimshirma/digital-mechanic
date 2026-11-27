import StopIcon from '@mui/icons-material/Stop'
import VolumeUpIcon from '@mui/icons-material/VolumeUp'
import { Button } from '@mui/material'
import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { Speaker } from '../voice/speaker.ts'

type Props = { speaker: Speaker | null; text: string }

// «Прочитать вслух» / «Остановить»; без синтеза речи или русского голоса кнопки нет
export function ReadAloudButton({ speaker, text }: Props) {
  const { t } = useTranslation()
  const [available, setAvailable] = useState(() => speaker?.available() ?? false)
  const [reading, setReading] = useState(false)
  const readingRef = useRef(false)

  // Русские голоса подгружаются позже страницы
  useEffect(() => {
    if (!speaker) return
    return speaker.subscribe(() => setAvailable(speaker.available()))
  }, [speaker])

  // Ушли со шага — чтение не продолжается
  useEffect(
    () => () => {
      if (readingRef.current) speaker?.stop()
    },
    [speaker],
  )

  if (!speaker || !available) return null

  async function toggle() {
    if (!speaker) return
    if (reading) {
      speaker.stop()
      return
    }
    readingRef.current = true
    setReading(true)
    try {
      await speaker.speak(text)
    } finally {
      readingRef.current = false
      setReading(false)
    }
  }

  return (
    <Button
      variant="outlined"
      startIcon={reading ? <StopIcon /> : <VolumeUpIcon />}
      onClick={() => void toggle()}
      sx={{ alignSelf: 'flex-start' }}
    >
      {reading ? t('readAloud.stop') : t('readAloud.start')}
    </Button>
  )
}
