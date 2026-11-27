import OpenInNewIcon from '@mui/icons-material/OpenInNew'
import { Link, List, ListItem, Typography } from '@mui/material'
import { useTranslation } from 'react-i18next'
import { pdfLink } from './documents.ts'
import type { Source } from './types.ts'

type Props = { sources: Source[]; documentIds: Map<string, string> }

// «документ, стр. N»: PDF открывается в новой вкладке на нужной странице
export function Sources({ sources, documentIds }: Props) {
  const { t } = useTranslation()
  return (
    <List dense disablePadding>
      {sources.map((source) => {
        const label = t('verdict.source', { document: source.document, page: source.page })
        const id = documentIds.get(source.document) ?? source.document
        return (
          <ListItem key={`${source.document}-${source.page}`} disableGutters>
            {documentIds.size > 0 && !documentIds.has(source.document) ? (
              <Typography>{label}</Typography>
            ) : (
              <Link href={pdfLink(id, source.page)} target="_blank" rel="noopener" sx={{ display: 'inline-flex', gap: 0.5, alignItems: 'center' }}>
                {label}
                <OpenInNewIcon fontSize="inherit" />
              </Link>
            )}
          </ListItem>
        )
      })}
    </List>
  )
}
