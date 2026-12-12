import { describe, expect, it } from 'vitest'
import { findQuote, findQuoteItems } from '../pdfHighlight'

const items = [{ str: 'A.2. Gambaran' }, { str: ' Umum' }, { str: 'Kegiatan ini  dilaksanakan oleh' }, { str: 'Direktorat Informasi Publik.' }, { str: 'Lampiran' }]

describe('findQuoteItems', () => {
  it('finds a quote spread over several text pieces, ignoring case and extra spaces', () => {
    expect(findQuoteItems(items, 'kegiatan ini dilaksanakan oleh direktorat')).toEqual([2, 3])
  })

  it('matches a quote that the pipeline cut short', () => {
    expect(findQuoteItems(items, 'A.2. Gambaran Umum Kegiatan ini dila…')).toEqual([0, 1, 2])
  })

  it('returns nothing for a missing or too short quote', () => {
    expect(findQuoteItems(items, 'tidak ada di halaman')).toEqual([])
    expect(findQuoteItems(items, 'A.')).toEqual([])
    expect(findQuoteItems(items, null)).toEqual([])
  })
})

describe('findQuoteItems after a label', () => {
  const identity = [{ str: 'Kementerian Negara/Lembaga' }, { str: ':' }, { str: '[MASKED DATA]' },
    { str: 'Unit Eselon I/II' }, { str: ':' }, { str: '[MASKED DATA]' }]

  it('takes the first quote after its label so two equal values are told apart', () => {
    expect(findQuoteItems(identity, '[MASKED DATA]', 'Unit Eselon I/II')).toEqual([5])
    expect(findQuoteItems(identity, '[MASKED DATA]', 'kementerian negara/lembaga')).toEqual([2])
  })

  it('falls back to the first quote when the label is missing, too short, or only after the quote', () => {
    expect(findQuoteItems(identity, '[MASKED DATA]', 'Program')).toEqual([2])
    expect(findQuoteItems(identity, '[MASKED DATA]', 'I/I')).toEqual([2])
    expect(findQuoteItems(identity, 'Kementerian Negara', 'Unit Eselon I/II')).toEqual([0])
    expect(findQuoteItems(identity, '[MASKED DATA]', null)).toEqual([2])
  })
})

describe('findQuote levels', () => {
  it('matches exactly first (level 1)', () => {
    expect(findQuote(items, 'kegiatan ini dilaksanakan oleh direktorat')).toEqual({ items: [2, 3], level: 1 })
  })

  it('ignores spaces and punctuation when a word is split or hyphenated, or quotes differ (level 2)', () => {
    const split = [{ str: 'Kementerian Komuni' }, { str: 'kasi dan Digital' }, { str: 'pelak-' }, { str: 'sanaan kegiatan “swakelola”' }]

    expect(findQuote(split, 'Kementerian Komunikasi dan Digital')).toEqual({ items: [0, 1], level: 2 })
    expect(findQuote(split, 'pelaksanaan kegiatan "swakelola"')).toEqual({ items: [2, 3], level: 2 })
  })

  it('finds a quote taken from a markdown table, whose cells are separated by pipes', () => {
    const table = [{ str: 'Kesalahan' }, { str: 'administrasi' }, { str: 'Lebih teliti membaca peraturan' }]

    expect(findQuote(table, '| Kesalahan administrasi | Lebih teliti membaca peraturan |')?.items).toEqual([0, 1, 2])
  })

  it('marks nothing when only part of the quote is on the page (the model changed its end)', () => {
    const page = [{ str: 'Metode pelaksanaan dari kegiatan ini adalah swakelola.' }, { str: 'Tahapan kegiatan' }]

    expect(findQuote(page, 'Metode pelaksanaan dari kegiatan ini adalah swakelola oleh tim internal')).toBeNull()
  })

  it('finds a short value right after its label, and marks the label with the value', () => {
    const identity = [{ str: 'Halaman 1' }, { str: 'Volume' }, { str: ':' }, { str: '1' }, { str: 'Satuan' }, { str: ':' }, { str: 'Layanan' }]

    expect(findQuote(identity, '1', 'Volume')).toEqual({ items: [1, 3], level: 2 })  // ":" tanpa huruf tidak ikut disorot
    expect(findQuote(identity, '1')).toBeNull()  // tanpa label nilai sependek ini tidak ditunjuk
  })

  it('finds the shorter label written in the document for a checklist field name, at its occurrence with the value', () => {
    const page = [{ str: 'Daftar isi Volume 3' }, { str: 'Volume/Target' }, { str: ':' }, { str: '50' }, { str: 'Satuan' }, { str: ':' }, { str: 'Dokumen' }]

    expect(findQuote(page, '50', 'Volume Rincian Output')).toEqual({ items: [1, 3], level: 2 })  // bukan "Volume" di daftar isi
    expect(findQuote(page, 'Dokumen', 'Satuan Rincian Output')?.items).toEqual([6])
  })

  it('marks nothing, not even the label, when the value is not near it', () => {
    const identity = [{ str: 'Volume' }, { str: ':' }, { str: '-' }]

    expect(findQuote(identity, '12', 'Volume')).toBeNull()
    expect(findQuote(identity, '12', 'Satuan')).toBeNull()
  })

  it('marks nothing for a short value without its label, even when it appears only once', () => {
    const page = [{ str: 'Volume/Target' }, { str: ':' }, { str: '50' }]

    expect(findQuote(page, '50', 'Jumlah Peserta')).toBeNull()
  })
})
