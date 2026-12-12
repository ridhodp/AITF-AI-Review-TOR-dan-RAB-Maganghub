import { useState } from 'react'
import { errorMessage } from '../api/errors'
import { fetchDocumentUrl } from '../api/reviewRequests'

/**
 * Membuka PDF TOR/RAB di tab baru (diunduh dengan token). `error` berisi pesan bila gagal.
 * `fetchUrl`: sumber PDF, bawaannya PDF pengajuan; draf memakai `fetchDraftDocumentUrl`.
 */
export function useOpenDocument(fetchUrl: (id: string, kind: 'tor' | 'rab') => Promise<string> = fetchDocumentUrl) {
  const [error, setError] = useState('')

  async function open(requestId: string, kind: 'tor' | 'rab') {
    setError('')
    // Tab dibuka sebelum menunggu unduhan; setelah await, browser menganggapnya pop-up dan memblokirnya.
    const tab = window.open('', '_blank')
    try {
      const url = await fetchUrl(requestId, kind)
      if (tab) tab.location.href = url
      setTimeout(() => URL.revokeObjectURL(url), 60_000)
    } catch (err) {
      tab?.close()
      setError(errorMessage(err))
    }
  }

  return { open, error }
}
