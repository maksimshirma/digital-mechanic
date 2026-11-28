import MicIcon from '@mui/icons-material/Mic'
import MicOffIcon from '@mui/icons-material/MicOff'
import { IconButton, Tooltip } from '@mui/material'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { RecognitionError, type Recognizer } from './recognizer.ts'

// Крупнее стандартных 24 px: по кнопке попадают в перчатках
const ICON_SIZE = 30

type Props = {
  recognizer: Recognizer | null
  disabled: boolean
  onPhrase: (text: string) => void
}

export function VoiceButton({ recognizer, disabled, onPhrase }: Props) {
  const { t } = useTranslation()
  const [listening, setListening] = useState(false)
  const [denied, setDenied] = useState(false)
  const unavailable = recognizer === null || denied

  async function listen() {
    if (!recognizer) return
    if (listening) {
      recognizer.stop()
      return
    }
    setListening(true)
    try {
      const text = await recognizer.listen()
      if (text) onPhrase(text)
    } catch (error) {
      if (error instanceof RecognitionError && error.denied) setDenied(true)
    } finally {
      setListening(false)
    }
  }

  if (unavailable) {
    return (
      <Tooltip title={t('voice.unavailable')} enterTouchDelay={0}>
        <span>
          <IconButton aria-label={t('voice.unavailable')} size="large" disabled>
            <MicOffIcon sx={{ fontSize: ICON_SIZE }} />
          </IconButton>
        </span>
      </Tooltip>
    )
  }
  return (
    <IconButton
      aria-label={listening ? t('voice.listening') : t('voice.start')}
      color={listening ? 'error' : 'default'}
      size="large"
      disabled={disabled}
      onClick={() => void listen()}
    >
      <MicIcon sx={{ fontSize: ICON_SIZE }} />
    </IconButton>
  )
}
