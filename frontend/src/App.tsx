import { Box, CircularProgress, CssBaseline, ThemeProvider } from '@mui/material'
import { useCallback, useEffect, useState } from 'react'
import { setUnauthorizedHandler } from './api/client.ts'
import { fetchRole, logout } from './auth/auth.ts'
import { LoginScreen } from './auth/LoginScreen.tsx'
import type { Role } from './api/types.ts'
import { ChiefApp } from './chief/ChiefApp.tsx'
import { MechanicApp } from './mechanic/MechanicApp.tsx'
import { theme } from './theme.ts'

type Auth = 'checking' | 'guest' | Role

function App() {
  const [auth, setAuth] = useState<Auth>('checking')

  const check = useCallback(() => {
    fetchRole().then(
      (role) => setAuth(role ?? 'guest'),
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
      {auth === 'guest' && <LoginScreen onLoggedIn={check} />}
      {auth === 'mechanic' && <MechanicApp onLogout={signOut} />}
      {auth === 'chief' && <ChiefApp onLogout={signOut} />}
    </ThemeProvider>
  )
}

export default App
