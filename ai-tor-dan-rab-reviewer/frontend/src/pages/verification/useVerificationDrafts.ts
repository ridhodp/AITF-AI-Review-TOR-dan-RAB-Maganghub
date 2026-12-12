// Perubahan ROCAN yang belum disimpan: state draf, cadangan di tab ini, simpan ke server, dan penjaga
// saat meninggalkan halaman. Dipisah dari halaman agar alur draf bisa dibaca di satu tempat.
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { createElement, useEffect, useRef, useState } from 'react'
import { useBlocker } from 'react-router-dom'
import { patchFinal, type FinalUpdate, type ResultItem, type ReviewResult } from '../../api/results'
import type { Category } from '../../api/reviewRequests'
import type { ConfirmOptions } from '../../components/ConfirmDialog'
import { applyEdit, type Draft, type Drafts } from './assessment'

type SavedDraft = { drafts: Drafts; category: Category | null; categoryNote?: string | null }
const draftPrefix = (id: string) => `verifikasi:${id}:`

/** Perubahan yang belum disimpan, per pengajuan dan revisi hasil; hanya untuk tab ini (sessionStorage). */
function readDraft(key: string): SavedDraft | null {
  try {
    const saved = JSON.parse(sessionStorage.getItem(key) ?? 'null') as SavedDraft | null
    return saved && (Object.keys(saved.drafts ?? {}).length || saved.category || saved.categoryNote != null)
      ? { drafts: saved.drafts ?? {}, category: saved.category ?? null, categoryNote: saved.categoryNote ?? null } : null
  } catch {
    return null
  }
}

function clearDrafts(id: string) {
  try {
    for (const key of Object.keys(sessionStorage)) if (key.startsWith(draftPrefix(id))) sessionStorage.removeItem(key)
  } catch {
    // Penyimpanan tidak tersedia: tidak ada yang perlu dibersihkan.
  }
}

export const isConflict = (err: unknown) => (err as { response?: { status?: number } } | null)?.response?.status === 409

type Options = {
  id: string
  result?: ReviewResult
  /** Dipanggil saat 409: data terbaru dimuat ulang, perubahan yang belum tersimpan dipertahankan. */
  reload: () => void
  confirm: (options: ConfirmOptions) => Promise<boolean>
}

export function useVerificationDrafts({ id, result, reload, confirm }: Options) {
  const queryClient = useQueryClient()
  const [drafts, setDrafts] = useState<Drafts>({})
  const [category, setCategory] = useState<Category | null>(null)
  // Catatan kategori yang belum disimpan; `null` = tidak berubah.
  const [categoryNote, setCategoryNote] = useState<string | null>(null)

  // "Simpan draf" menyimpan ke server (hasil_final belum terlihat Satker sampai finalisasi). Perubahan yang belum
  // disimpan juga bertahan saat halaman dimuat ulang di tab ini.
  // Kuncinya memuat revisi: draf untuk revisi lama tidak dipulihkan ke data yang sudah berubah.
  const draftKey = result ? `${draftPrefix(id)}${result.hasil_final.revision}` : null
  const [restoredKey, setRestoredKey] = useState<string | null>(null)
  // Jumlah perubahan yang dipulihkan dari tab ini; diberitahukan sebentar lewat Toast, lalu disembunyikan.
  const [restored, setRestored] = useState(0)
  if (draftKey && draftKey !== restoredKey) {
    setRestoredKey(draftKey)
    const saved = readDraft(draftKey)
    if (saved) {
      setDrafts(saved.drafts)
      setCategory(saved.category)
      setCategoryNote(saved.categoryNote ?? null)
      setRestored(Object.keys(saved.drafts).length + (saved.category ? 1 : 0) + (saved.categoryNote != null ? 1 : 0))
    }
  }

  const save = useMutation({
    mutationFn: (body: FinalUpdate) => patchFinal(id, body),
    onSuccess: (saved) => {
      clearDrafts(id)
      queryClient.setQueryData(['request', id, 'result'], saved)
      setDrafts({})
      setCategory(null)
      setCategoryNote(null)
      setRestored(0)
    },
    onError: (err) => {
      if (!isConflict(err)) return
      // 409 berarti revisi tertinggal ATAU pengajuan sudah difinalisasi orang lain: muat ulang keduanya.
      queryClient.invalidateQueries({ queryKey: ['request', id], exact: true })
      reload()
    },
  })

  const changes = Object.keys(drafts).length + (category !== null ? 1 : 0) + (categoryNote !== null ? 1 : 0)
  const dirty = changes > 0
  useEffect(() => {
    if (!draftKey || draftKey !== restoredKey) return
    try {
      if (dirty) sessionStorage.setItem(draftKey, JSON.stringify({ drafts, category, categoryNote } satisfies SavedDraft))
      else sessionStorage.removeItem(draftKey)
    } catch {
      // Penyimpanan tidak tersedia: perubahan tetap ada sampai halaman ditutup.
    }
  }, [draftKey, restoredKey, drafts, category, categoryNote, dirty])

  const blocker = useBlocker(dirty)
  // Efek bisa berjalan lagi selama dialog terbuka; jangan bertanya dua kali.
  const asking = useRef(false)
  useEffect(() => {
    if (blocker.state !== 'blocked' || asking.current) return
    asking.current = true
    confirm({
      title: 'Tinggalkan halaman?',
      message: createElement('p', null, 'Perubahan yang belum disimpan akan hilang.'),
      confirmLabel: 'Tinggalkan', danger: true,
    }).then((leave) => {
      asking.current = false
      // Memilih "Tinggalkan" berarti membuang perubahan, termasuk salinannya di tab ini.
      if (leave) {
        clearDrafts(id)
        blocker.proceed()
      } else {
        blocker.reset()
      }
    })
  }, [blocker, confirm, id])
  useEffect(() => {
    if (!dirty) return
    const warn = (event: BeforeUnloadEvent) => event.preventDefault()
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])

  function edit(item: ResultItem, patch: Draft) {
    setDrafts((previous) => applyEdit(previous, item, patch))
  }

  /** Pilih kategori final; memilih kembali kategori tersimpan bukan perubahan. */
  function chooseCategory(next: Category) {
    setCategory(next === result?.hasil_final.final_category ? null : next)
  }

  /** Tulis catatan kategori; kembali sama dengan yang tersimpan bukan perubahan. */
  function writeCategoryNote(next: string) {
    setCategoryNote(next === (result?.hasil_final.category_note ?? '') ? null : next)
  }

  function submit() {
    if (!result) return
    const edits = Object.entries(drafts)
    const body: FinalUpdate = { expected_revision: result.hasil_final.revision }
    if (edits.length) body.items = edits.map(([item_id, draft]) => ({ item_id, ...draft }))
    if (category !== null) body.final_category = category
    if (categoryNote !== null) body.category_note = categoryNote
    save.mutate(body)
  }

  return {
    drafts, category, categoryNote, edit, chooseCategory, writeCategoryNote, submit, save, dirty, changes,
    restored, dismissRestored: () => setRestored(0),
  }
}
