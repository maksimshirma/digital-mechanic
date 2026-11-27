import ArrowBackIcon from '@mui/icons-material/ArrowBack'
import { Button } from '@mui/material'
import { useTranslation } from 'react-i18next'

export function Back({ onClick }: { onClick: () => void }) {
  const { t } = useTranslation()
  return (
    <Button startIcon={<ArrowBackIcon />} onClick={onClick} sx={{ alignSelf: 'flex-start' }}>
      {t('shell.back')}
    </Button>
  )
}
