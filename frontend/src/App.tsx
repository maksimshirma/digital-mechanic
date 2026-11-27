import { Box, CircularProgress, CssBaseline, ThemeProvider } from '@mui/material'
import { useCallback, useEffect, useState } from 'react'
import { setUnauthorizedHandler } from './api/client.ts'
import { fetchRole, logout } from './auth/auth.ts'
import { LoginScreen } from './auth/LoginScreen.tsx'
import { MechanicApp } from './mechanic/MechanicApp.tsx'
import { theme } from './theme.ts'

type Auth = 'checking' | 'guest' | 'signed-in'

function App() {
  const [auth, setAuth] = useState<Auth>('checking')

  const check = useCallback(() => {
    fetchRole().then(
      (role) => setAuth(role ? 'signed-in' : 'guest'),
      // Сервер недоступен: показываем вход, ошибку покажет попытка входа
      () => setAuth('guest'),
    )
  }, [])

  useEffect(() => {
    // 401 на любом запросе возвращает на вход
    setUnauthorizedHandler(() => setAuth('guest'))
    check()
  }, [check])

  async function signOut() {
    try {
      await logout()
    } catch {
      // Выход локальный, даже если сервер не ответил
    }
    setAuth('guest')
  }

  return (
    <ThemeProvider theme={theme}>
      <CssBaseline />
      {auth === 'checking' && (
        <Box sx={{ minHeight: '100dvh', display: 'grid', placeItems: 'center' }}>
          <CircularProgress aria-label="loading" />
        </Box>
      )}
      {auth === 'guest' && <LoginScreen onLoggedIn={() => setAuth('signed-in')} />}
      {auth === 'signed-in' && <MechanicApp onLogout={signOut} />}
    </ThemeProvider>
  )
}

export default App
