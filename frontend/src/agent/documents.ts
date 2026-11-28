import { useEffect, useState } from 'react'
import { apiJson } from '../api/client.ts'

type LibraryDocument = { id: string; title: string }

// Агент ссылается на документ по названию; PDF отдаётся по id из библиотеки
export function useDocumentIds(): Map<string, string> {
  const [ids, setIds] = useState<Map<string, string>>(new Map())
  useEffect(() => {
    let current = true
    apiJson<LibraryDocument[]>('/library/documents').then(
      (documents) => current && setIds(new Map(documents.map((d) => [d.title, d.id]))),
      () => {},
    )
    return () => {
      current = false
    }
  }, [])
  return ids
}

export function figureLink(figureId: string): string {
  return `/api/figures/${encodeURIComponent(figureId)}`
}

export function pdfLink(documentId: string, page: number): string {
  return `/api/documents/${encodeURIComponent(documentId)}/file#page=${page}`
}
