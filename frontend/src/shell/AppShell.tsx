import ArrowBackIcon from '@mui/icons-material/ArrowBack'
import MenuIcon from '@mui/icons-material/Menu'
import {
  AppBar,
  Box,
  Container,
  IconButton,
  Menu,
  MenuItem,
  Toolbar,
  Typography,
} from '@mui/material'
import { useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Logo } from './Logo.tsx'

type Props = {
  title: string
  onBack?: () => void
  onLogout: () => void
  // Дополнительные пункты меню (переключатель демо, «Как пользоваться»); функция получает закрытие меню
  menuExtra?: ReactNode | ((closeMenu: () => void) => ReactNode)
  // Действие в шапке шага (например, «Завершить»)
  action?: ReactNode
  // Общие состояния над содержимым шага: нет связи, лимит
  banner?: ReactNode
  // Ширина содержимого: у механика телефон, у главного механика таблицы и графики
  maxWidth?: 'sm' | 'lg'
  children: ReactNode
}

export function AppShell({
  title,
  onBack,
  onLogout,
  menuExtra,
  action,
  banner,
  maxWidth = 'sm',
  children,
}: Props) {
  const { t } = useTranslation()
  const [anchor, setAnchor] = useState<HTMLElement | null>(null)

  return (
    <Box sx={{ minHeight: '100dvh', bgcolor: 'background.default', overflowX: 'hidden' }}>
      <AppBar position="sticky" elevation={0}>
        <Toolbar sx={{ gap: 1, px: { xs: 1, sm: 2 } }}>
          {onBack && (
            <IconButton color="inherit" edge="start" onClick={onBack} aria-label={t('shell.back')}>
              <ArrowBackIcon />
            </IconButton>
          )}
          {/* Светлая подложка: на фирменном синем чёрная линия логотипа не видна */}
          <Box sx={{ bgcolor: 'common.white', borderRadius: 1, px: 0.75, py: 0.5, flexShrink: 0 }}>
            <Logo sx={{ width: 56, height: 'auto' }} />
          </Box>
          <Typography variant="h6" component="h1" noWrap sx={{ flex: 1, minWidth: 0 }}>
            {title}
          </Typography>
          {action}
          <IconButton
            color="inherit"
            edge="end"
            aria-label={t('shell.menu')}
            onClick={(event) => setAnchor(event.currentTarget)}
          >
            <MenuIcon />
          </IconButton>
          <Menu anchorEl={anchor} open={anchor !== null} onClose={() => setAnchor(null)}>
            {typeof menuExtra === 'function' ? menuExtra(() => setAnchor(null)) : menuExtra}
            <MenuItem
              onClick={() => {
                setAnchor(null)
                onLogout()
              }}
            >
              {t('shell.logout')}
            </MenuItem>
          </Menu>
        </Toolbar>
      </AppBar>
      {banner}
      <Container maxWidth={maxWidth} sx={{ py: 2, px: 2 }}>
        {children}
      </Container>
    </Box>
  )
}
