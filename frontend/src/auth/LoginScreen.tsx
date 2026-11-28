import { Alert, Box, Button, Paper, TextField, Typography } from '@mui/material'
import { useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { Logo } from '../shell/Logo.tsx'
import { login } from './auth.ts'

type Props = { onLoggedIn: () => void }

export function LoginScreen({ onLoggedIn }: Props) {
  const { t } = useTranslation()
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!code.trim() || busy) return
    setBusy(true)
    setError(null)
    try {
      const result = await login(code.trim())
      if (result.status === 'ok') {
        onLoggedIn()
        return
      }
      setError(
        result.status === 'wrong'
          ? t('login.wrong')
          : t('login.locked', { seconds: result.retryAfter }),
      )
    } catch {
      setError(t('common.unavailable'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Box sx={{ minHeight: '100dvh', display: 'grid', placeItems: 'center', px: 2 }}>
      <Paper component="form" onSubmit={submit} sx={{ p: 3, width: '100%', maxWidth: 400 }}>
        <Logo sx={{ width: '100%', maxWidth: 280, height: 'auto', mx: 'auto', mb: 2 }} />
        <Typography variant="h5" component="h1" gutterBottom>
          {t('shell.title')}
        </Typography>
        <Typography color="text.secondary" sx={{ mb: 2 }}>
          {t('login.hint')}
        </Typography>
        <TextField
          label={t('login.code')}
          type="password"
          autoComplete="current-password"
          value={code}
          onChange={(event) => setCode(event.target.value)}
          fullWidth
          autoFocus
        />
        {error && (
          <Alert severity="error" sx={{ mt: 2 }}>
            {error}
          </Alert>
        )}
        <Button type="submit" variant="contained" size="large" fullWidth sx={{ mt: 2 }} disabled={busy}>
          {t('login.submit')}
        </Button>
      </Paper>
    </Box>
  )
}
