import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { categoryDisplayCode, isFallback, reorderCategories, type CategoryRow } from '../api/categories'
import { errorMessage } from '../api/errors'
import type { Category } from '../api/reviewRequests'
import { CATEGORY_QUERY_KEY } from '../hooks/useCategories'
import type { useConfirm } from '../hooks/useConfirm'

type Confirm = ReturnType<typeof useConfirm>[1]

/** Pindahkan satu kode dari posisi `from` ke `to`. */
function move(codes: Category[], from: number, to: number): Category[] {
  const next = [...codes]
  const [code] = next.splice(from, 1)
  next.splice(to, 0, code)
  return next
}

/**
 * Atur urutan kategori: seret baris atau pakai tombol naik/turun. Nomor K1, K2, ... tetap di tempatnya; isinya yang
 * berpindah. RO Non-Strategis terkunci di akhir. Disimpan setelah dikonfirmasi.
 */
export default function CategoryOrderEditor({ rows, confirm, onDone }: { rows: CategoryRow[]; confirm: Confirm; onDone: () => void }) {
  const queryClient = useQueryClient()
  const movable = rows.filter((row) => !isFallback(row))
  const fallback = rows.filter(isFallback)
  const byCode = new Map(rows.map((row) => [row.code, row]))
  const [codes, setCodes] = useState<Category[]>(() => movable.map((row) => row.code))
  const [dragging, setDragging] = useState<number | null>(null)
  const changed = codes.some((code, index) => code !== movable[index]?.code)

  const save = useMutation({
    mutationFn: reorderCategories,
    onSuccess: (result) => {
      queryClient.setQueryData(CATEGORY_QUERY_KEY, result)
      onDone()
    },
  })

  function step(index: number, offset: number) {
    const target = index + offset
    if (target >= 0 && target < codes.length) setCodes(move(codes, index, target))
  }

  async function submit() {
    if (!changed || save.isPending) return
    const ok = await confirm({
      title: 'Ubah urutan kategori?',
      message: (
        <>
          <ol className="urutan-konfirmasi">
            {codes.map((code, index) => {
              const row = byCode.get(code)!
              const before = categoryDisplayCode(row)
              const now = `K${index + 1}`
              return (
                <li key={code}>
                  <strong>{now}</strong> – {row.name}{before !== now && <span className="redup"> (sebelumnya {before})</span>}
                </li>
              )
            })}
          </ol>
          <p>Reviu berikutnya memeriksa kategori dengan urutan ini. Pengajuan yang sudah dikirim tetap menampilkan nomor dan nama kategori saat diajukan.</p>
        </>
      ),
      confirmLabel: 'Ubah urutan',
    })
    if (ok) save.mutate(codes)
  }

  return (
    <section aria-labelledby="judul-urutan">
      <h2 id="judul-urutan">Atur urutan kategori</h2>
      <p className="redup">Seret baris, atau pakai tombol naik dan turun. Nomor K1, K2, dan seterusnya tetap; isinya yang berpindah.</p>
      <ol className="urutan-kategori">
        {codes.map((code, index) => {
          const row = byCode.get(code)!
          return (
            <li
              key={code} draggable className={dragging === index ? 'urutan-diseret' : undefined}
              onDragStart={(event) => {
                // Firefox hanya memulai seret bila ada data.
                event.dataTransfer.setData('text/plain', code)
                event.dataTransfer.effectAllowed = 'move'
                setDragging(index)
              }}
              onDragOver={(event) => {
                event.preventDefault()
                if (dragging === null || dragging === index) return
                setCodes(move(codes, dragging, index))
                setDragging(index)
              }}
              onDrop={(event) => event.preventDefault()}
              onDragEnd={() => setDragging(null)}
            >
              <span className="urutan-pegangan" aria-hidden="true">⠿</span>
              <span className="kode">K{index + 1}</span>
              <span className="urutan-nama">
                {row.name}
                {categoryDisplayCode(row) !== `K${index + 1}` && <small className="redup">sebelumnya {categoryDisplayCode(row)}</small>}
              </span>
              <span className="aksi aksi-ikon">
                <button type="button" className="tombol-aksi" aria-label={`Naikkan ${row.name}`} disabled={index === 0} onClick={() => step(index, -1)}>▲</button>
                <button type="button" className="tombol-aksi" aria-label={`Turunkan ${row.name}`} disabled={index === codes.length - 1} onClick={() => step(index, 1)}>▼</button>
              </span>
            </li>
          )
        })}
        {fallback.map((row) => (
          <li key={row.code} className="urutan-terkunci" title="RO Non-Strategis selalu berada di urutan terakhir">
            <span className="urutan-pegangan" aria-hidden="true" />
            <span className="kode">K{codes.length + 1}</span>
            <span className="urutan-nama">{row.name}<small className="redup">selalu terakhir</small></span>
          </li>
        ))}
      </ol>
      {save.isError && <p className="pesan-error" role="alert">{errorMessage(save.error)}</p>}
      <div className="aksi">
        <button type="button" className="button" disabled={save.isPending} onClick={onDone}>Batal</button>
        <button type="button" className="button button-primary" disabled={!changed || save.isPending} onClick={submit}>Simpan urutan</button>
      </div>
    </section>
  )
}
