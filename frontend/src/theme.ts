import { createTheme } from '@mui/material/styles'

// Только светлая тема, но приглушённая: днём читается на улице, в тёмном цеху не слепит
export const theme = createTheme({
  palette: {
    mode: 'light',
    primary: { main: '#1f3a5f' },
    background: { default: '#ebe8e1', paper: '#f6f4ef' },
  },
  shape: { borderRadius: 10 },
  typography: {
    fontFamily: "system-ui, 'Segoe UI', Roboto, sans-serif",
    button: { textTransform: 'none', fontWeight: 600 },
  },
  components: {
    MuiButton: { defaultProps: { disableElevation: true } },
  },
})
