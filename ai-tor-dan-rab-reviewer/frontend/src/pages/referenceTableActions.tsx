import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState, type ReactNode } from 'react'
import { errorMessage } from '../api/errors'
import {
  activateTable, activeFor, checkName, deleteReferenceTable, describeTable, fetchTablePdfUrl, type ReferenceTable,
} from '../api/referenceTables'
import { useConfirm } from '../hooks/useConfirm'

export const TABLES_KEY = ['reference-tables']

/** Buka PDF sumber tabel di tab baru (penampil PDF browser), seperti ikon mata di daftar dokumen acuan. */
export function useTablePdf() {
  const [error, setError] = useState('')
  async function open(id: string) {
    setError('')
    // Tab dibuka sebelum menunggu unduhan; setelah await, browser menganggapnya pop-up dan memblokirnya.
    const tab = window.open('', '_blank')
    try {
      const url = await fetchTablePdfUrl(id)
      if (tab) tab.location.href = url
      setTimeout(() => URL.revokeObjectURL(url), 60_000)
    } catch (err) {
      tab?.close()
      setError(errorMessage(err))
    }
  }
  return { open, error }
}

const UNCHANGED = 'Hasil reviu yang sudah selesai tidak berubah.'

/** Aktifkan dan hapus tabel SBM/BAS dengan konfirmasi; dipakai daftar dan halaman periksa. */
export function useReferenceTableActions(tables: ReferenceTable[], onDeleted?: () => void) {
  const queryClient = useQueryClient()
  const [dialog, confirm] = useConfirm()
  const refresh = () => queryClient.invalidateQueries({ queryKey: TABLES_KEY })
  const activation = useMutation({
    mutationFn: (table: ReferenceTable) => activateTable(table.id),
    onSuccess: refresh,
  })
  const remove = useMutation({
    mutationFn: (table: ReferenceTable) => deleteReferenceTable(table.id),
    onSuccess: () => {
      onDeleted?.()
      return refresh()
    },
  })

  async function activate(table: ReferenceTable) {
    const current = activeFor(tables, table)
    const pending = table.warnings.length
    const message: ReactNode = (
      <>
        <p>
          Pemeriksaan {checkName(table.table_type)} berikutnya akan memakai tabel ini
          {current ? <>, menggantikan <strong>{describeTable(current)}</strong></> : null}. {UNCHANGED}
        </p>
        {current && !current.is_builtin && <p>{describeTable(current)} lalu dihapus beserta PDF-nya.</p>}
        {pending > 0 && <p>Masih ada {pending} hal yang perlu diperiksa. Tetap aktifkan?</p>}
      </>
    )
    if (await confirm({ title: `Aktifkan ${describeTable(table)}?`, message, confirmLabel: 'Aktifkan' })) {
      activation.mutate(table)
    }
  }

  async function confirmDelete(table: ReferenceTable) {
    const inUse = table.status === 'active'
    const message = (
      <>
        <p><strong>{describeTable(table)}</strong> dihapus beserta PDF-nya dan tidak bisa dikembalikan.</p>
        {inUse && (
          <p>
            Pemeriksaan {checkName(table.table_type)} berikutnya akan memakai: <strong>{table.replacement ?? 'tabel bawaan sistem'}</strong>. {UNCHANGED}
          </p>
        )}
      </>
    )
    const title = inUse ? `Hapus ${describeTable(table)}?` : table.status === 'failed' ? 'Hapus tabel yang gagal diproses?' : 'Hapus draf tabel?'
    if (await confirm({ title, message, confirmLabel: 'Hapus', danger: true })) remove.mutate(table)
  }

  const failure = activation.error ?? remove.error
  return {
    dialog,
    activate,
    remove: confirmDelete,
    busy: activation.isPending || remove.isPending,
    error: failure ? errorMessage(failure) : '',
  }
}
