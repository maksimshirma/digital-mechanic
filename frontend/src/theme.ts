import { createTheme } from '@mui/material/styles'

// Только светлая тема: читается на улице и в цеху
export const theme = createTheme({
  palette: {
    mode: 'light',
    primary: { main: '#1f3a5f' },
    background: { default: '#f5f7fa', paper: '#ffffff' },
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
