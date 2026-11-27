import { Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, Typography } from '@mui/material'
import { useTranslation } from 'react-i18next'

type Props = { open: boolean; onReady: () => void; onCancel: () => void }

// Схема: машина сбоку, под моторным отсеком (слева) телефон микрофоном вверх
function EngineDiagram({ label }: { label: string }) {
  return (
    <Box component="svg" role="img" aria-label={label} viewBox="0 0 240 110" sx={{ width: '100%', maxHeight: 160 }}>
      <rect x="10" y="30" width="150" height="40" rx="6" fill="#d8d3c8" stroke="#1f3a5f" strokeWidth="2" />
      <rect x="160" y="14" width="70" height="56" rx="6" fill="#e4e0d6" stroke="#1f3a5f" strokeWidth="2" />
      <rect x="22" y="40" width="46" height="22" rx="3" fill="#1f3a5f" />
      <circle cx="50" cy="82" r="14" fill="#444" />
      <circle cx="190" cy="82" r="14" fill="#444" />
      <rect x="28" y="86" width="26" height="14" rx="3" fill="#2e7d32" />
      <path d="M41 84 V70" stroke="#2e7d32" strokeWidth="3" markerEnd="url(#arrow)" />
      <defs>
        <marker id="arrow" markerWidth="6" markerHeight="6" refX="3" refY="3" orient="auto">
          <path d="M0 0 L6 3 L0 6 Z" fill="#2e7d32" />
        </marker>
      </defs>
    </Box>
  )
}

// Напоминание перед каждой записью: холостой ход и положение телефона
export function RecordingReminder({ open, onReady, onCancel }: Props) {
  const { t } = useTranslation()
  return (
    <Dialog open={open} onClose={onCancel} fullWidth>
      <DialogTitle>{t('reminder.title')}</DialogTitle>
      <DialogContent>
        <EngineDiagram label={t('reminder.diagramAlt')} />
        <Typography>{t('reminder.text')}</Typography>
      </DialogContent>
      <DialogActions sx={{ flexDirection: 'column', alignItems: 'stretch', gap: 1, p: 2 }}>
        <Button variant="contained" size="large" onClick={onReady}>
          {t('reminder.ready')}
        </Button>
        <Button onClick={onCancel}>{t('reminder.cancel')}</Button>
      </DialogActions>
    </Dialog>
  )
}
