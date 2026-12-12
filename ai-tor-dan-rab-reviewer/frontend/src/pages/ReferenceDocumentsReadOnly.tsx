import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { errorMessage } from '../api/errors'
import { DOC_TYPES, listActiveReferenceDocuments, VALIDITY_LABEL } from '../api/referenceDocuments'
import DataTable from '../components/DataTable'
import FilterPanel from '../components/FilterPanel'
import { useFilterDraft } from '../hooks/useFilterDraft'
import Pagination from '../components/Pagination'
import { tanggal } from '../format'
import { usePageSize } from '../hooks/usePageSize'
import { usePageTitle } from '../hooks/usePageTitle'
import ReferenceTablesSection from './ReferenceTablesSection'

/** Dokumen acuan untuk Satuan Kerja, bertata letak sama dengan halaman ROCAN: tabel SBM/BAS yang dipakai, lalu dokumen
 *  aktif untuk penilaian substansi. Semuanya hanya dibaca. */
export default function ReferenceDocumentsReadOnly() {
  usePageTitle('Dokumen acuan')
  const [offset, setOffset] = useState(0)
  const [pageSize, setPageSize] = usePageSize('dokumen-acuan')
  const [search, setSearch] = useState('')
  const [type, setType] = useState('')
  const filter = useFilterDraft({ search, type })
  const documents = useQuery({
    queryKey: ['reference-documents', 'active', offset, pageSize],
    queryFn: () => listActiveReferenceDocuments({ limit: pageSize, offset }),
  })

  const list = documents.data?.rows ?? []
  const needle = search.trim().toLowerCase()
  const shown = list.filter((item) => (!type || item.doc_type === type) && (!needle || [item.title, item.number].some((text) => text?.toLowerCase().includes(needle))))

  return (
    <>
      <div className="kepala">
        <div>
          <h1>Dokumen acuan</h1>
          <p>Tarif SBM dan kode akun BAS untuk pemeriksaan RAB, serta peraturan dan pedoman untuk menilai substansi.</p>
        </div>
      </div>

      <ReferenceTablesSection />

      <section className="bagian" aria-labelledby="dokumen-substansi">
        <div className="bagian-kepala">
          <div>
            <h2 id="dokumen-substansi">Dokumen untuk penilaian substansi</h2>
            <p className="redup">Peraturan dan pedoman yang dirujuk saat menilai substansi pengajuan. Daftar ini hanya untuk dibaca.</p>
          </div>
        </div>

        {documents.isError && <p className="pesan-error" role="alert">{errorMessage(documents.error)}</p>}
        {documents.isPending && <p className="redup">Memuat dokumen.</p>}
        {documents.isSuccess && list.length === 0 && <p className="kosong">Belum ada dokumen acuan yang dipakai.</p>}

        {list.length > 0 && (
          <FilterPanel
            title="dokumen acuan" active={!!search || !!type} changed={filter.changed}
            onApply={() => { setSearch(filter.draft.search); setType(filter.draft.type) }}
            onClear={() => { setSearch(''); setType(''); filter.reset({ search: '', type: '' }) }}
          >
            <div className="field">
              <label htmlFor="cari-acuan">Cari judul atau nomor</label>
              <input id="cari-acuan" type="search" value={filter.draft.search} onChange={(event) => filter.set({ search: event.target.value })} />
            </div>
            <div className="field">
              <label htmlFor="saring-jenis-acuan">Jenis dokumen</label>
              <select id="saring-jenis-acuan" value={filter.draft.type} onChange={(event) => filter.set({ type: event.target.value })}>
                <option value="">Semua</option>
                {Object.entries(DOC_TYPES).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            </div>
            <p className="redup">Menyaring dokumen di halaman ini.</p>
          </FilterPanel>
        )}
        {list.length > 0 && shown.length === 0 && <p className="kosong">Tidak ada dokumen yang cocok dengan filter di halaman ini.</p>}

        {shown.length > 0 && (
          <DataTable
            numbered offset={offset} rows={shown} rowKey={(item) => item.id}
            columns={[
              {
                id: 'judul', header: 'Dokumen', sortValue: (item) => item.title,
                cell: (item) => <>{item.title}{item.number && <small>{item.number}</small>}</>,
              },
              { id: 'jenis', header: 'Jenis', sortValue: (item) => DOC_TYPES[item.doc_type] ?? item.doc_type, cell: (item) => DOC_TYPES[item.doc_type] ?? item.doc_type },
              { id: 'tahun', header: 'Tahun', className: 'kode', sortValue: (item) => item.effective_year, cell: (item) => item.effective_year ?? '-' },
              { id: 'berlaku', header: 'Keberlakuan', sortValue: (item) => VALIDITY_LABEL[item.validity] ?? item.validity, cell: (item) => VALIDITY_LABEL[item.validity] ?? item.validity },
              { id: 'unggah', header: 'Diunggah', sortValue: (item) => item.uploaded_at, cell: (item) => tanggal(item.uploaded_at) },
            ]}
          />
        )}
        <Pagination
          offset={offset} shown={list.length} total={documents.data?.total ?? null} pageSize={pageSize} onChange={setOffset}
          onPageSize={(size) => { setPageSize(size); setOffset(0) }}
        />
      </section>
    </>
  )
}
