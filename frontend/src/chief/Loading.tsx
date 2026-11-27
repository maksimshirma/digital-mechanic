import { Box, CircularProgress } from '@mui/material'

export function Loading({ label }: { label: string }) {
  return (
    <Box sx={{ display: 'grid', placeItems: 'center', py: 3 }}>
      <CircularProgress aria-label={label} />
    </Box>
  )
}
