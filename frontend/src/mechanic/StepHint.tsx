import { Typography } from '@mui/material'

// Что сделать на этом шаге: одна короткая фраза над содержимым, под общими состояниями
export function StepHint({ children }: { children: string }) {
  return (
    <Typography role="note" variant="h6" component="p" sx={{ fontWeight: 600 }}>
      {children}
    </Typography>
  )
}
