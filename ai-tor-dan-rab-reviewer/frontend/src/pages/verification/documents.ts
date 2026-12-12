import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'
import { fetchReferenceFile } from '../../api/referenceDocuments'
import { fetchDocumentUrl } from '../../api/reviewRequests'
import { referenceTitle, type Evidence } from '../../api/results'
import type { DocumentKind, DocumentView } from './DocumentPane'

/** URL objek PDF TOR/RAB pengajuan untuk penampil (satu unduhan per dokumen, hanya saat ditampilkan). */
export function useDocumentUrl(id: string, kind: 'tor' | 'rab', enabled = true) {
  return useQuery({ queryKey: ['document', id, kind], queryFn: () => fetchDocumentUrl(id, kind), staleTime: Infinity, gcTime: Infinity, enabled })
}

/** Berkas dokumen acuan yang dibuka dari bukti atau acuan: diunduh sekali per dokumen selama halaman verifikasi terbuka. */
export function useReferenceFile(id: string, documentId: string | undefined) {
  return useQuery({
    queryKey: ['document', id, 'acuan', documentId], queryFn: () => fetchReferenceFile(documentId!),
    staleTime: Infinity, gcTime: Infinity, enabled: !!documentId,
  })
}

/** URL objek menahan berkas di memori: dilepas saat halaman verifikasi ditutup, bukan saat penampilnya disembunyikan. */
export function useReleaseDocuments(id: string) {
  const queryClient = useQueryClient()
  useEffect(() => () => {
    for (const [, held] of queryClient.getQueriesData<string | { url: string }>({ queryKey: ['document', id] })) {
      const url = typeof held === 'string' ? held : held?.url
      if (url) URL.revokeObjectURL(url)
    }
    queryClient.removeQueries({ queryKey: ['document', id] })
  }, [id, queryClient])
}

/** Tampilan dokumen untuk bukti yang diklik. Dokumen acuan: kutipannya dicari di seluruh halaman itu, tanpa label bagian TOR. */
export function evidenceView(entry: Evidence, shown: DocumentView): DocumentView {
  const jump = (shown.jump ?? 0) + 1
  if (entry.source === 'reference_document' && entry.document_id) {
    const reference = { id: entry.document_id, title: referenceTitle(entry) }
    return { kind: 'acuan', reference, page: entry.page ?? undefined, quote: entry.quote, jump }
  }
  return { kind: entry.source as DocumentKind, reference: shown.reference, page: entry.page ?? undefined, quote: entry.quote, bbox: entry.bbox, anchor: entry.section, jump }
}
