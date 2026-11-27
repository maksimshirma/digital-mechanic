import { createTheme } from '@mui/material/styles'
import { theme } from '../theme.ts'

// Крупные цели нажатия под грязные руки: только экраны механика, главный механик сидит на общей теме
export const mechanicTheme = createTheme(theme, {
  // Базовый шрифт 18 px (1.125rem при корне 16 px); варианты базовой темы уже посчитаны, их заменяем явно
  typography: {
    body1: { fontSize: '1.125rem' },
    body2: { fontSize: '1rem' },
    button: { fontSize: '1.125rem' },
  },
  components: {
    MuiButton: {
      styleOverrides: { root: { minHeight: 48 } },
      variants: [
        // Главная кнопка шага: во всю ширину, не ниже 56 px
        { props: { variant: 'contained', size: 'large' }, style: { width: '100%', minHeight: 56 } },
      ],
    },
    MuiIconButton: { styleOverrides: { root: { minWidth: 48, minHeight: 48 } } },
    MuiListItemButton: { styleOverrides: { root: { minHeight: 56 } } },
    MuiMenuItem: { styleOverrides: { root: { minHeight: 48 } } },
  },
})
