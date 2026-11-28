import { Box, type SxProps, type Theme } from '@mui/material'

// Широкий логотип: чёрно-красная линия на прозрачном фоне; на тёмном фоне нужна светлая подложка
export function Logo({ sx }: { sx?: SxProps<Theme> }) {
  return <Box component="img" src="/logo-wide.png" alt="" sx={{ display: 'block', ...sx }} />
}
