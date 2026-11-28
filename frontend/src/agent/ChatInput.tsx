import AddPhotoAlternateIcon from '@mui/icons-material/AddPhotoAlternate'
import CloseIcon from '@mui/icons-material/Close'
import SendIcon from '@mui/icons-material/Send'
import { Box, IconButton, Paper, Stack, TextField } from '@mui/material'
import { useState, type ChangeEvent, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { compressToDataUrl } from '../photos/compress.ts'
import { parseVoice, type Recognizer } from '../voice/recognizer.ts'
import { VoiceButton } from '../voice/VoiceButton.tsx'

export const MAX_PHOTOS = 3
// Крупнее стандартных 24 px, как у кнопки голоса
const ICON_SIZE = 30

type Props = {
  disabled: boolean
  text: string
  onText: (text: string) => void
  onSend: (text: string, images: string[]) => void
  // Распознавание речи; null — браузер не умеет
  recognizer: Recognizer | null
}

export function ChatInput({ disabled, text, onText, onSend, recognizer }: Props) {
  const { t } = useTranslation()
  const [images, setImages] = useState<string[]>([])

  async function attach(event: ChangeEvent<HTMLInputElement>) {
    const files = Array.from(event.target.files ?? []).slice(0, MAX_PHOTOS - images.length)
    event.target.value = ''
    const added = await Promise.all(files.map((file) => compressToDataUrl(file)))
    setImages((current) => [...current, ...added].slice(0, MAX_PHOTOS))
  }

  function send(value: string) {
    if (disabled || !value.trim()) return
    onSend(value.trim(), images)
    onText('')
    setImages([])
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    send(text)
  }

  // Распознанный текст встаёт в поле; «… отправить» в конце фразы отправляет сразу
  function phrase(raw: string) {
    const voice = parseVoice(raw)
    const combined = [text.trim(), voice.text].filter(Boolean).join(' ')
    if (voice.send && combined) send(combined)
    else onText(combined)
  }

  return (
    <Paper component="form" onSubmit={submit} sx={{ p: 1 }}>
      {images.length > 0 && (
        <Stack direction="row" spacing={1} sx={{ mb: 1 }}>
          {images.map((image, index) => (
            <Box key={index} sx={{ position: 'relative' }}>
              <Box component="img" src={image} alt={t('chat.photo', { number: index + 1 })} sx={{ width: 56, height: 56, objectFit: 'cover', borderRadius: 1 }} />
              <IconButton
                size="small"
                aria-label={t('chat.removePhoto', { number: index + 1 })}
                onClick={() => setImages((current) => current.filter((_, i) => i !== index))}
                sx={{ position: 'absolute', top: -10, right: -10, bgcolor: 'background.paper' }}
              >
                <CloseIcon fontSize="small" />
              </IconButton>
            </Box>
          ))}
        </Stack>
      )}
      <Stack direction="row" spacing={0.5} sx={{ alignItems: 'flex-end' }}>
        <IconButton
          component="label"
          aria-label={t('chat.attach')}
          size="large"
          disabled={disabled || images.length >= MAX_PHOTOS}
        >
          <AddPhotoAlternateIcon sx={{ fontSize: ICON_SIZE }} />
          <input hidden type="file" accept="image/*" multiple onChange={(event) => void attach(event)} />
        </IconButton>
        <VoiceButton recognizer={recognizer} disabled={disabled} onPhrase={phrase} />
        <TextField
          value={text}
          onChange={(event) => onText(event.target.value)}
          placeholder={t('chat.placeholder')}
          slotProps={{ htmlInput: { 'aria-label': t('chat.placeholder') } }}
          multiline
          maxRows={4}
          size="small"
          fullWidth
        />
        <IconButton type="submit" color="primary" aria-label={t('chat.send')} disabled={disabled || !text.trim()}>
          <SendIcon />
        </IconButton>
      </Stack>
    </Paper>
  )
}
