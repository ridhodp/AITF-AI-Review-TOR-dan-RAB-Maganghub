import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { DRAFTS_KEY, deleteDraft, listDrafts, type RequestDraft } from '../api/drafts'
import { errorMessage } from '../api/errors'
import { jam, tanggal } from '../format'
import { useConfirm } from '../hooks/useConfirm'
import TableScroll from './TableScroll'

function draftTitle(draft: RequestDraft): string {
  return draft.title ?? draft.parent_title ?? 'Tanpa judul'
}

function continueLink(draft: RequestDraft): string {
  return draft.parent_request_id ? `/pengajuan/${draft.parent_request_id}#kirim-revisi` : `/pengajuan/draf/${draft.id}`
}

function roLabel(draft: RequestDraft) {
  const h = draft.hierarchy
  if (!h) return <span className="redup">Belum dipilih</span>
  return <><span className="kode">{[h.program_code, h.activity_code, h.kro_code, h.ro_code].join('.')}</span><small className="redup">{h.ro_name}</small></>
}

/** Draf Satker yang belum dikirim (pengajuan baru dan revisi). Tidak tampil bila tidak ada draf. */
export default function DraftList() {
  const queryClient = useQueryClient()
  const [confirmDialog, confirm] = useConfirm()
  const drafts = useQuery({ queryKey: DRAFTS_KEY, queryFn: () => listDrafts() })
  const remove = useMutation({
    mutationFn: deleteDraft,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: DRAFTS_KEY }),
  })

  async function discard(draft: RequestDraft) {
    const ok = await confirm({
      title: 'Hapus draf?', message: `Draf "${draftTitle(draft)}" beserta PDF-nya dihapus dan tidak bisa dikembalikan.`,
      confirmLabel: 'Hapus draf', danger: true,
    })
    if (ok) remove.mutate(draft.id)
  }

  if (drafts.isError) return <p className="pesan-error" role="alert">Draf tidak dapat dimuat: {errorMessage(drafts.error)}</p>
  if (!drafts.data?.length) return null
  return (
    <section className="bagian" aria-labelledby="judul-draf">
      {confirmDialog}
      <h2 id="judul-draf">Draf ({drafts.data.length})</h2>
      <p className="redup">Belum dikirim dan belum direviu. Hanya Anda yang dapat melihatnya.</p>
      {remove.isError && <p className="pesan-error" role="alert">{errorMessage(remove.error)}</p>}
      <TableScroll>
        <table className="table">
          <thead>
            <tr><th>Usulan</th><th>Jenis</th><th>Rincian Output</th><th>Terakhir disimpan</th><th>Aksi</th></tr>
          </thead>
          <tbody>
            {drafts.data.map((draft) => (
              <tr key={draft.id}>
                <td>{draftTitle(draft)}</td>
                <td>{draft.parent_request_id ? `Revisi versi ${draft.parent_version_number}` : 'Pengajuan baru'}</td>
                <td>{roLabel(draft)}</td>
                <td className="nowrap">{tanggal(draft.updated_at)}<small>{jam(draft.updated_at)}</small></td>
                <td className="nowrap">
                  <Link to={continueLink(draft)} aria-label={`Lanjutkan draf ${draftTitle(draft)}`}>Lanjutkan</Link>
                  {' · '}
                  <button type="button" className="button-polos" disabled={remove.isPending} aria-label={`Hapus draf ${draftTitle(draft)}`}
                    onClick={() => discard(draft)}>Hapus</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </TableScroll>
    </section>
  )
}
