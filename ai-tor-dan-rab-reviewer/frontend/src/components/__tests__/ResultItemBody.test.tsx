import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import type { Evidence, ResultItem } from '../../api/results'
import ResultItemBody, { FoundReferences } from '../ResultItemBody'
import { markdownTable, numberedItems } from '../../evidenceText'

const item = (evidence: ResultItem['evidence']): ResultItem => ({ item_id: 'i1', explanation: 'Biaya disebut.', evidence })
const quotes = (...texts: string[]): Evidence[] => texts.map((quote) => ({ source: 'tor', quote }))

describe('ResultItemBody manual check', () => {
  it('says the result needs a manual check only when the AI asked for one', () => {
    const { rerender } = render(<ResultItemBody item={{ ...item([]), needs_check: 'Bukti kutipan tidak ditemukan di TOR' }} />)
    expect(screen.getByText(/Periksa manual:/).closest('p')).toHaveTextContent('Periksa manual: Bukti kutipan tidak ditemukan di TOR.')

    rerender(<ResultItemBody item={item([])} />)
    expect(screen.queryByText(/Periksa manual/)).not.toBeInTheDocument()
  })
})

describe('ResultItemBody evidence', () => {
  it('names the section and shows the model summary when there is no verbatim quote', () => {
    render(<ResultItemBody item={item([{ source: 'tor', section: 'E. Biaya dan sumber anggaran', summary: 'Biaya Rp. 437.750.000 dari PNBP.' }])} />)

    expect(screen.getByText('Bukti dari TOR, E. Biaya dan sumber anggaran')).toBeInTheDocument()
    expect(screen.getByText('Biaya Rp. 437.750.000 dari PNBP.')).not.toHaveClass('bukti-ringkasan')
  })

  it('shows the verbatim quote with the model summary under it, and the recommendation', () => {
    render(<ResultItemBody item={{ ...item([{ source: 'tor', page: 2, quote: 'sebesar Rp1.850.000.000', summary: 'ringkasan' }]), recommendation: 'Cantumkan nilai biaya.' }} />)

    expect(screen.getByText('sebesar Rp1.850.000.000').tagName).toBe('Q')
    expect(screen.getByText('ringkasan')).toHaveClass('bukti-ringkasan')
    expect(screen.getByText(/Cantumkan nilai biaya/)).toBeInTheDocument()
    expect(screen.getByText('hal. 2')).toBeInTheDocument()  // tanpa penampil dokumen: halaman ditulis saja
  })

  it('writes the document of several quotes once and lists every quote the same way', () => {
    render(<ResultItemBody item={item(quotes('Peraturan Menteri Keuangan Nomor 174', 'Layanan BMN', 'Peraturan Menteri Keuangan Nomor 32'))} />)

    expect(screen.getAllByText(/^Bukti dari/)).toHaveLength(1)
    expect(screen.getByText('Bukti dari TOR')).toBeInTheDocument()
    expect(within(screen.getByRole('list')).getAllByRole('listitem').map((li) => li.textContent)).toEqual(
      ['Peraturan Menteri Keuangan Nomor 174', 'Layanan BMN', 'Peraturan Menteri Keuangan Nomor 32'])
  })

  it('keeps one heading per document and section, in the order they first appear', () => {
    render(<ResultItemBody item={item([
      { source: 'tor', section: 'Latar Belakang', quote: 'a' }, { source: 'rab', section: 'Satuan Ukur', quote: 'b' },
      { source: 'tor', section: 'Latar Belakang', quote: 'c' }, { source: 'tor', quote: 'd' },
    ])} />)

    expect(screen.getAllByText(/^Bukti dari/).map((node) => node.textContent)).toEqual(
      ['Bukti dari TOR, Latar Belakang', 'Bukti dari RAB, Satuan Ukur', 'Bukti dari TOR'])
    const first = screen.getByText('Bukti dari TOR, Latar Belakang').parentElement!
    expect(within(first).getAllByRole('listitem').map((li) => li.textContent)).toEqual(['a', 'c'])
  })

  it('folds the evidence behind a summary that counts it', async () => {
    const user = userEvent.setup()
    render(<ResultItemBody item={item(quotes('Layanan BMN', 'Peraturan Menteri'))} foldEvidence />)

    const fold = screen.getByText('Bukti dari TOR (2)').closest('details')!
    expect(fold).not.toHaveAttribute('open')
    expect(screen.queryByText('Bukti dari TOR')).not.toBeInTheDocument()  // judulnya sudah di ringkasan
    await user.click(screen.getByText('Bukti dari TOR (2)'))
    expect(fold).toHaveAttribute('open')
  })

  it('names a fold of several documents plainly and keeps their headings inside', () => {
    render(<ResultItemBody item={item([{ source: 'tor', quote: 'a' }, { source: 'rab', quote: 'b' }])} foldEvidence />)

    expect(screen.getByText('Bukti (2)')).toBeInTheDocument()
    expect(screen.getAllByText(/^Bukti dari/).map((node) => node.textContent)).toEqual(['Bukti dari TOR', 'Bukti dari RAB'])
  })

  it('gives TOR or RAB evidence a button to its page from the backend but not a reference document', async () => {
    const user = userEvent.setup()
    const onEvidence = vi.fn()
    const evidence: Evidence[] = [{ source: 'tor', page: 3, quote: 'Layanan BMN' }, { source: 'reference_document', page: 12, quote: 'Pasal 5' }]
    render(<ResultItemBody item={item(evidence)} onEvidence={onEvidence} />)

    await user.click(screen.getByRole('button', { name: 'TOR, hal. 3' }))
    expect(screen.getByRole('button', { name: 'TOR, hal. 3' })).toHaveTextContent('Lihat hal. 3')
    expect(onEvidence).toHaveBeenCalledWith(evidence[0])
    expect(screen.getAllByRole('button')).toHaveLength(1)
    expect(screen.getByText('hal. 12')).toBeInTheDocument()
  })

  it('gives no button to evidence without a page from the backend, whatever its quote or label', () => {
    const evidence: Evidence[] = [{ source: 'rab', quote: 'Belanja Bahan' }, { source: 'tor', section: 'Volume' }, { source: 'tor' },
      { source: 'rab', page: 4, quote: 'Belanja Modal' }]
    render(<ResultItemBody item={item(evidence)} onEvidence={vi.fn()} />)

    expect(screen.getAllByRole('button')).toHaveLength(1)
    expect(screen.getByRole('button', { name: 'RAB, hal. 4' })).toHaveTextContent('Lihat hal. 4')
    expect(screen.queryByText('Lihat di dokumen')).not.toBeInTheDocument()
  })
})

describe('ResultItemBody aspects (5W+1H)', () => {
  const aspects = [
    { kode: 'WHAT', lolos: true, alasan: 'Keluaran dijelaskan.' },
    { kode: 'WHO', lolos: false, alasan: "Bagian 'penerima manfaat' tidak ditemukan di TOR." },
    { kode: 'WHEN', lolos: true, alasan: 'Jadwal bulanan ada.' },
  ]

  it('shows one line of marks, then every reason with the failed aspects first', () => {
    render(<ResultItemBody item={{ ...item([]), explanation: 'WHAT ✔ · WHO ✘ · WHEN ✔\nWHO: …', aspects }} />)

    expect(screen.getByLabelText('Hasil per aspek')).toHaveTextContent('WHAT ✔WHO ✘WHEN ✔')
    const reasons = within(screen.getByLabelText('Alasan per aspek')).getAllByRole('listitem')
    expect(reasons.map((reason) => reason.textContent)).toEqual([
      "✘ WHO: Bagian 'penerima manfaat' tidak ditemukan di TOR.",
      '✔ WHAT: Keluaran dijelaskan.',
      '✔ WHEN: Jadwal bulanan ada.',
    ])
    expect(reasons[0]).toHaveClass('aspek-alasan-gagal')
    expect(reasons[1]).toHaveClass('aspek-alasan-lolos')
    expect(screen.queryByText(/WHAT ✔ · WHO ✘/)).not.toBeInTheDocument()  // explanation tidak diulang
  })

  it('explains every aspect when all pass and skips an aspect without a reason', () => {
    const passed = [{ kode: 'WHAT', lolos: true, alasan: 'Keluaran dijelaskan.' }, { kode: 'WHY', lolos: true, alasan: ' ' }]
    render(<ResultItemBody item={{ ...item([]), aspects: passed }} />)

    expect(within(screen.getByLabelText('Alasan per aspek')).getAllByRole('listitem').map((reason) => reason.textContent))
      .toEqual(['✔ WHAT: Keluaran dijelaskan.'])
  })

  it('labels evidence with its aspect', () => {
    render(<ResultItemBody item={item([{ source: 'tor', section: 'Latar Belakang', quote: 'a', aspect: 'WHAT' }])} />)

    expect(screen.getByText('WHAT · Bukti dari TOR, Latar Belakang')).toBeInTheDocument()
  })
})

describe('ResultItemBody detail table', () => {
  const detail: ResultItem['detail_table'] = {
    title: 'Rincian Reviu Kodefikasi Komponen Belanja',
    reference: 'Kedirjen Perbendaharaan No: KEP-331/PB/2021',
    tables: [{
      title: null,
      headers: ['No', 'Kode akun', 'Uraian RAB', 'Hasil'],
      rows: [['1', '521211', 'Belanja Bahan', 'Sesuai'], ['2', '524111', 'Belanja Perjalanan Biasa', 'Tidak sesuai'], ['3', '521219', 'Belanja Barang', 'Periksa manual']],
    }],
  }

  it('replaces the evidence list with a Rincian button that opens the table in a dialog', async () => {
    render(<ResultItemBody item={{ ...item(quotes('Belanja Bahan')), detail_table: detail }} />)

    expect(screen.queryByText(/Bukti dari/)).not.toBeInTheDocument()
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: 'Rincian' }))

    const dialog = screen.getByRole('dialog', { name: 'Rincian Reviu Kodefikasi Komponen Belanja' })
    expect(within(dialog).getByText('Dokumen Acuan: Kedirjen Perbendaharaan No: KEP-331/PB/2021')).toBeInTheDocument()
    expect(within(dialog).getAllByRole('columnheader').map((cell) => cell.textContent)).toEqual(['No', 'Kode akun', 'Uraian RAB', 'Hasil'])
    expect(within(dialog).getByText('Tidak sesuai')).toHaveClass('hasil-tidak')
    expect(within(dialog).getByText('Periksa manual')).toHaveClass('hasil-manual')

    await userEvent.click(within(dialog).getByRole('button', { name: 'Tutup rincian' }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  it('opens the dialog outside the table the button sits in, so the checklist table styles do not reach it', async () => {
    render(<table className="table tabel-verifikasi"><tbody><tr><td><ResultItemBody item={{ ...item([]), detail_table: detail }} /></td></tr></tbody></table>)

    await userEvent.click(screen.getByRole('button', { name: 'Rincian' }))

    const dialog = screen.getByRole('dialog', { name: 'Rincian Reviu Kodefikasi Komponen Belanja' })
    expect(dialog.closest('table')).toBeNull()
    expect(within(dialog).getAllByRole('row')[0]).toHaveTextContent('NoKode akunUraian RABHasil')  // judul kolom di baris pertama
  })

  it('leaves the note of a matching row empty and keeps the note of rows that do not match or need a manual check', async () => {
    const withNotes: ResultItem['detail_table'] = { title: 'Rincian', reference: null, tables: [{
      title: null, headers: ['No', 'Hasil', 'Keterangan'],
      rows: [['1', 'Sesuai', 'uraian sama persis dengan BAS'], ['2', 'Tidak sesuai', 'kode tidak ada di BAS'], ['3', 'Periksa manual', 'uraian BAS rusak']],
    }] }
    render(<ResultItemBody item={{ ...item([]), detail_table: withNotes }} />)

    await userEvent.click(screen.getByRole('button', { name: 'Rincian' }))

    const rows = within(screen.getByRole('dialog')).getAllByRole('row').slice(1)
    expect(rows.map((row) => within(row).getAllByRole('cell')[2].textContent)).toEqual(['–', 'kode tidak ada di BAS', 'uraian BAS rusak'])
  })

  it('shortens the SBM match to its last step and every SBM path in the note, and drops the technical matching notes', async () => {
    const path = 'Standar Biaya Masukan Tahun Anggaran 2026 Yang Bersifat Sebagai Batas Tertinggi > HONORARIUM NARASUMBER/MODERATOR > Honorarium Narasumber'
    const daily = 'Standar Biaya Masukan Tahun Anggaran 2026 Yang Bersifat Sebagai Batas Tertinggi > SATUAN BIAYA UANG HARIAN DALA'
    const sbm: ResultItem['detail_table'] = { title: 'Rincian SBM', reference: null, tables: [{
      title: null, headers: ['No', 'Padanan SBM', 'Hasil', 'Keterangan'],
      rows: [['1', path, 'Tidak sesuai', `Harga Rp1.200.000 melebihi batas Rp900.000 (Batas tertinggi) untuk ${path}. Cara pencocokan: konteks. Wilayah uraian: yogyakarta.`],
             ['2', 'Uang Harian Perjalanan Dinas Dalam Negeri', 'Periksa manual',
              `Uraian tidak menyebut nama provinsi. Cara pencocokan: konteks. Kata tidak dikenali: bandung, tiket. Kandidat SBM: 28.1 (${daily}; nilai 360.000); 28.1 (${daily}; nilai 370.000).`]],
    }] }
    render(<ResultItemBody item={{ ...item([]), detail_table: sbm }} />)

    await userEvent.click(screen.getByRole('button', { name: 'Rincian' }))

    const [first, second] = within(screen.getByRole('dialog')).getAllByRole('row').slice(1).map((row) => within(row).getAllByRole('cell'))
    expect(first[1]).toHaveTextContent(/^Honorarium Narasumber$/)
    expect(within(first[1]).getByTitle(path)).toBeInTheDocument()  // jalur lengkap di tooltip
    expect(first[3]).toHaveTextContent(/^Harga Rp1\.200\.000 melebihi batas Rp900\.000 \(Batas tertinggi\) untuk Honorarium Narasumber\.$/)
    expect(second[1]).toHaveTextContent(/^Uang Harian Perjalanan Dinas Dalam Negeri$/)
    // kandidat Tim A belum disaring wilayah: dibuang, besarannya ada di kolom Besaran SBM
    expect(second[3]).toHaveTextContent(/^Uraian tidak menyebut nama provinsi\.$/)
  })

  it('shortens every candidate of a multi-tariff SBM match and writes a repeated one once', async () => {
    const sbm: ResultItem['detail_table'] = { title: 'Rincian SBM', reference: null, tables: [{
      title: null, headers: ['No', 'Padanan SBM'],
      rows: [['1', 'Paket Rapat > Menteri, Setingkat Menteri / dan tarif lain (Fullboard)'],
             ['2', 'Keputusan Menteri > Ketua / Keputusan Presiden > Koordinator/Ketua / Keputusan Eselon I > Ketua']],
    }] }
    render(<ResultItemBody item={{ ...item([]), detail_table: sbm }} />)

    await userEvent.click(screen.getByRole('button', { name: 'Rincian' }))

    const cells = within(screen.getByRole('dialog')).getAllByRole('row').slice(1).map((row) => within(row).getAllByRole('cell')[1])
    expect(cells[0]).toHaveTextContent(/^Menteri, Setingkat Menteri \/ dan tarif lain \(Fullboard\)$/)
    expect(cells[1]).toHaveTextContent(/^Ketua \/ Koordinator\/Ketua$/)
  })

  it('puts the Rincian button after the explanation', () => {
    render(<ResultItemBody item={{ ...item([]), explanation: '1 akun tidak sesuai BAS.', detail_table: detail }} />)

    const explanation = screen.getByText('1 akun tidak sesuai BAS.')
    expect(explanation.compareDocumentPosition(screen.getByRole('button', { name: 'Rincian' })) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('shows every table with its title, and says when a long table was cut', async () => {
    const support: ResultItem['detail_table'] = {
      title: 'Rincian Reviu Komponen Biaya Pendukung', reference: null, tables: [
        { title: 'Rincian Komponen Pendukung', headers: ['No', 'Uraian item'], rows: [['1', 'Konsumsi Rapat (makan)']], total_rows: 5 },
        { title: 'Rincian Perhitungan Komponen Pendukung', headers: ['Komponen', 'Nilai (Rp)'], rows: [['a. Honorarium kegiatan', '607,500,000'], ['Σ a–f (biaya pendukung)', '700,000,000']] },
      ],
    }
    render(<ResultItemBody item={{ ...item([]), detail_table: support }} />)

    await userEvent.click(screen.getByRole('button', { name: 'Rincian' }))

    const dialog = screen.getByRole('dialog')
    expect(within(dialog).getAllByRole('heading', { level: 3 }).map((h) => h.textContent)).toEqual(['Rincian Komponen Pendukung', 'Rincian Perhitungan Komponen Pendukung'])
    expect(within(dialog).queryByText(/Dokumen Acuan/)).not.toBeInTheDocument()
    expect(within(dialog).getByText('Ditampilkan 1 dari 5 baris.')).toBeInTheDocument()
    expect(within(dialog).getByText('Total Biaya Pendukung')).toBeInTheDocument()
    expect(within(dialog).queryByText(/Σ/)).not.toBeInTheDocument()
  })

  it('keeps the evidence list when the item has no detail table', () => {
    render(<ResultItemBody item={{ ...item(quotes('Belanja Bahan')), detail_table: { title: 'x', reference: null, tables: [] } }} />)

    expect(screen.queryByRole('button', { name: 'Rincian' })).not.toBeInTheDocument()
    expect(screen.getByText('Bukti dari TOR')).toBeInTheDocument()
  })
})

describe('numbered quotes', () => {
  it('shows a numbered list that the extraction flattened as one item per line', () => {
    const { container } = render(<ResultItemBody item={item(quotes('1. Nilai Akuntabilitas Kinerja 2. Nilai Maturitas SPIP 3. Persentase (%) Batas Tertinggi Temuan'))} />)

    expect([...container.querySelectorAll('.bukti-daftar li')].map((li) => li.textContent))
      .toEqual(['Nilai Akuntabilitas Kinerja', 'Nilai Maturitas SPIP', 'Persentase (%) Batas Tertinggi Temuan'])
  })

  it('keeps an ordinary quote or numbers out of order as one quote, but lists a single numbered item', () => {
    expect(numberedItems('Peraturan Menteri Nomor 1 Tahun 2025')).toBeNull()
    expect(numberedItems('1. Satu-satunya butir')).toEqual(['Satu-satunya butir'])
    expect(numberedItems('Pasal 2. Ayat 3. Huruf')).toBeNull()
    expect(numberedItems('1. A 2. B 3. C')).toEqual(['A', 'B', 'C'])
  })
})

const FLAT_TABLE = '| No | Aktivitas | PIC | Bulan | | --- | --- | --- | --- | | 1 | Pengarah | [MASKED PIC] | 1, 2 | | | Inisiasi rapat | | 2, 3 |'

describe('markdownTable', () => {
  it('reads a table whose rows were put on one line, empty cells included', () => {
    expect(markdownTable(FLAT_TABLE)).toEqual({
      headers: ['No', 'Aktivitas', 'PIC', 'Bulan'],
      rows: [['1', 'Pengarah', '[MASKED PIC]', '1, 2'], ['', 'Inisiasi rapat', '', '2, 3']],
    })
  })

  it('reads a table with its line breaks and alignment marks', () => {
    expect(markdownTable('| A | B |\n|:---|---:|\n| 1 | 2 |\n| 3 | 4 |')).toEqual({ headers: ['A', 'B'], rows: [['1', '2'], ['3', '4']] })
  })

  it.each([
    ['no separator row', '| A | B | | 1 | 2 |'],
    ['cells that do not fill the columns', '| A | B | | --- | --- | | 1 | 2 | 3 |'],
    ['a header with other columns', '| A | | --- | --- | | 1 | 2 |'],
    ['text before the table', 'Jadwal: | A | B | | --- | --- | | 1 | 2 |'],
    ['text before a table with matching cells', 'Jadwal | A | | --- | --- | | 1 | 2 |'],
    ['an extra cell between rows', '| A | B | | --- | --- | | 1 | 2 | x | 3 | 4 |'],
    ['a last row with too few cells', '| A | B | | --- | --- | | 1 | 2 | | 3 |'],
    ['no rows', '| A | B | | --- | --- |'],
    ['plain text', 'Rapat koordinasi - - - bulanan'],
  ])('leaves %s as text', (_case, quote) => {
    expect(markdownTable(quote)).toBeNull()
  })
})

describe('ResultItemBody reference origin', () => {
  const ref = (quote: string, section_path?: string): Evidence => ({
    source: 'reference_document', section: 'PMK 41 Tahun 2026 — Bagian Kedua > Pasal 5', quote, ...(section_path ? { section_path } : {}),
  })

  it('shows the full heading path of a reference under its short heading', () => {
    render(<ResultItemBody item={item([ref('Biaya pendukung', 'Bab II Perencanaan > Bagian Kedua > Pasal 5')])} />)

    expect(screen.getByText('Bukti dari Dokumen acuan, PMK 41 Tahun 2026 — Bagian Kedua > Pasal 5')).toBeInTheDocument()
    expect(screen.getByText('Asal: Bab II Perencanaan > Bagian Kedua > Pasal 5')).toHaveClass('bukti-asal')
  })

  it('shows no origin line when nothing of the heading path was left out', () => {
    render(<ResultItemBody item={item([ref('Biaya pendukung')])} />)
    expect(screen.queryByText(/^Asal:/)).not.toBeInTheDocument()
  })

  it('keeps references with the same short heading apart when they come from different chapters', () => {
    render(<ResultItemBody item={item([
      ref('Biaya pendukung', 'Bab II Perencanaan > Bagian Kedua > Pasal 5'),
      ref('Biaya rapat', 'Bab IV Pelaksanaan > Bagian Kedua > Pasal 5'),
      ref('Biaya cetak', 'Bab II Perencanaan > Bagian Kedua > Pasal 5'),
    ])} />)

    const origins = screen.getAllByText(/^Asal:/)
    expect(origins.map((line) => line.textContent)).toEqual([
      'Asal: Bab II Perencanaan > Bagian Kedua > Pasal 5', 'Asal: Bab IV Pelaksanaan > Bagian Kedua > Pasal 5'])
    expect(within(origins[0].closest('.bukti-kelompok') as HTMLElement).getAllByRole('listitem')).toHaveLength(2)
  })

  it('still shows the origin when a single folded group has its heading in the summary', () => {
    render(<ResultItemBody item={item([ref('Biaya pendukung', 'Bab II Perencanaan > Bagian Kedua > Pasal 5')])} foldEvidence />)
    expect(screen.getByText('Asal: Bab II Perencanaan > Bagian Kedua > Pasal 5')).toBeInTheDocument()
  })
})

describe('ResultItemBody quote forms', () => {
  it('shows a markdown table quote as a table', () => {
    render(<ResultItemBody item={item(quotes(FLAT_TABLE))} />)

    const table = screen.getByRole('table')
    expect(within(table).getAllByRole('columnheader').map((cell) => cell.textContent)).toEqual(['No', 'Aktivitas', 'PIC', 'Bulan'])
    expect(within(table).getAllByRole('row')).toHaveLength(3)
    expect(screen.queryByText(/---/)).not.toBeInTheDocument()
  })

  it('puts a table quote in its own sideways scroll area that the keyboard can reach', () => {
    render(<ResultItemBody item={item(quotes(FLAT_TABLE))} />)

    const area = screen.getByRole('region', { name: 'Tabel kutipan' })
    expect(area).toHaveAttribute('tabindex', '0')
    expect(within(area).getByRole('table')).toBeInTheDocument()
  })

  it('keeps the line breaks of a plain quote', () => {
    render(<ResultItemBody item={item(quotes('Unit Eselon I: A\nUnit Eselon II: B'))} />)
    expect(screen.getByText(/Unit Eselon I: A/).tagName).toBe('Q')
    expect(screen.getByText(/Unit Eselon I: A/).textContent).toBe('Unit Eselon I: A\nUnit Eselon II: B')
  })

  it('shows evidence from a picture as the picture and its page, without the automatic description', async () => {
    const user = userEvent.setup()
    const onEvidence = vi.fn()
    const evidence: Evidence[] = [{ source: 'tor', page: 5, figure: true }, { source: 'tor', figure: true }]
    render(<ResultItemBody item={item(evidence)} onEvidence={onEvidence} />)

    await user.click(screen.getByRole('button', { name: 'Gambar di hal. 5' }))
    expect(onEvidence).toHaveBeenCalledWith(evidence[0])
    expect(screen.getAllByRole('button')).toHaveLength(1)
    expect(screen.getByText('Gambar')).toBeInTheDocument()
    expect(screen.queryByText(/Lihat hal/)).not.toBeInTheDocument()
  })

  it('writes the page of a picture without a document viewer', () => {
    render(<ResultItemBody item={item([{ source: 'tor', page: 5, figure: true }])} />)
    expect(screen.getByText('Gambar di hal. 5').tagName).toBe('SPAN')
  })
})

describe('ResultItemBody references found by the search', () => {
  const references: ResultItem['references'] = [
    { code: 'R1', title: 'Renstra Komdigi', section: 'Bab 3 > Sasaran', pages: [158, 159], score: 0.6123, text: 'Sasaran strategis 1.', cited: false },
    { code: 'R2', title: 'PMK 41 Tahun 2026', section: 'Pasal 5', pages: [17], score: 0.8, text: 'Biaya pendukung.', cited: true },
    { code: 'R3', title: 'Perpres 12', text: 'Prioritas nasional.', cited: false },
  ]

  it('lists every reference sent to the model, folded, and marks the ones it cited', async () => {
    render(<ResultItemBody item={{ ...item([]), references }} />)

    const summary = screen.getByText('Dokumen acuan hasil pencarian (3)')
    expect(summary.closest('details')).not.toHaveAttribute('open')
    await userEvent.click(summary)
    const details = summary.closest('details') as HTMLElement
    expect(within(details).getByText(/R1 · Renstra Komdigi — Bab 3 > Sasaran/)).toHaveTextContent(/^R1 · Renstra Komdigi — Bab 3 > Sasaran · hal\. 158, 159 · skor 0\.61$/)
    expect(within(details).getByText('Sasaran strategis 1.').tagName).toBe('Q')
    expect(within(details).getByText(/R2 · PMK 41/)).toHaveTextContent(/^R2 · PMK 41 Tahun 2026 — Pasal 5 · hal\. 17 · skor 0\.80 dikutip AI$/)
    expect(within(details).getByText(/R3 · Perpres 12/)).toHaveTextContent(/^R3 · Perpres 12$/)
    expect(within(details).getAllByText('dikutip AI')).toHaveLength(1)
  })

  it('takes another title and writes the category of each reference in front when asked', () => {
    render(<FoundReferences references={[{ code: 'R1', category: 'K1', title: 'PKPN', cited: false }]} title="Dokumen acuan yang ditemukan" categoryLabel={(code) => `#${code}`} />)

    expect(screen.getByText('Dokumen acuan yang ditemukan (1)')).toBeInTheDocument()
    expect(screen.getByText(/R1 · PKPN/)).toHaveTextContent(/^#K1 · R1 · PKPN$/)
  })

  it('still lists a reference the model cited, and shows nothing when there are none', () => {
    const { rerender } = render(<ResultItemBody item={{ ...item([]), references: [references![1]] }} />)
    expect(screen.getByText('Dokumen acuan hasil pencarian (1)')).toBeInTheDocument()

    rerender(<ResultItemBody item={item([])} />)
    expect(screen.queryByText(/Dokumen acuan/)).not.toBeInTheDocument()
  })
})


describe('ResultItemBody opening reference documents', () => {
  const references: ResultItem['references'] = [
    { code: 'R1', title: 'Renstra 2025-2029', section: '6. Penyiaran', pages: [43], document_id: 'doc-renstra',
      text: '6. Penyiaran\nDisrupsi digital.', cited: true },
    { code: 'R2', title: 'Perpres 12', text: 'Prioritas nasional.', cited: false },  // no document: cannot be opened
  ]
  const quoted: Evidence = { source: 'reference_document', document_id: 'doc-renstra', section: 'Renstra 2025-2029 — 6. Penyiaran', quote: 'Disrupsi digital.' }

  it('opens a quote the AI took from a reference document, on the page of the reference it came from', async () => {
    const onEvidence = vi.fn()
    render(<ResultItemBody item={{ ...item([quoted]), references }} onEvidence={onEvidence} />)

    // The quote comes first; the reference R1 below it opens the same page.
    const [fromQuote, fromReference] = screen.getAllByRole('button', { name: 'Renstra 2025-2029, hal. 43' })
    await userEvent.click(fromQuote)

    expect(onEvidence).toHaveBeenCalledWith({ ...quoted, page: 43 })
    expect(fromReference.closest('details')).toHaveClass('acuan-ditemukan')
  })

  it('opens a reference quote whose page is unknown at the start of its document', async () => {
    const onEvidence = vi.fn()
    render(<ResultItemBody item={item([quoted])} onEvidence={onEvidence} />)

    expect(screen.getByRole('button', { name: 'Buka Renstra 2025-2029' })).toHaveTextContent('Buka dokumen')
    await userEvent.click(screen.getByRole('button', { name: 'Buka Renstra 2025-2029' }))
    expect(onEvidence).toHaveBeenCalledWith(quoted)
  })

  it('opens a reference found by the search on its page with its text, when its document is known', async () => {
    const onEvidence = vi.fn()
    render(<FoundReferences references={references} onEvidence={onEvidence} />)

    await userEvent.click(screen.getByText('Dokumen acuan hasil pencarian (2)'))
    await userEvent.click(screen.getByRole('button', { name: 'Renstra 2025-2029, hal. 43' }))

    expect(onEvidence).toHaveBeenCalledWith(expect.objectContaining({ document_id: 'doc-renstra', page: 43, quote: 'Disrupsi digital.' }))
    expect(screen.getAllByRole('button')).toHaveLength(1)  // R2 has no document
  })

  it('offers no button without a place to open the document, or without a document', () => {
    render(<ResultItemBody item={{ ...item([quoted, { ...quoted, document_id: null }]), references }} />)

    expect(screen.queryByRole('button')).not.toBeInTheDocument()
  })
})
