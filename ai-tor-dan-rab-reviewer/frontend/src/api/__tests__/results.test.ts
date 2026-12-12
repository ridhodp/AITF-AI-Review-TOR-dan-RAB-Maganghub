import { describe, expect, it } from 'vitest'
import { resultItem } from '../../test-fixtures'
import { referenceBody, referenceEvidence, referenceTitle, sectionRuns, withReferencePages, type FoundReference } from '../results'

const at = (id: string, section: string | null) => resultItem({ item_id: id, display_code: id, section })

describe('sectionRuns', () => {
  it('puts consecutive items of one section under a single heading and keeps their order', () => {
    const runs = sectionRuns([at('a', 'I. TOR'), at('b', ' I. TOR '), at('c', 'II. Program'), at('d', 'I. TOR'), at('e', null), at('f', '')])

    expect(runs.map((run) => [run.section, run.items.map((item) => item.item_id)])).toEqual([
      ['I. TOR', ['a', 'b']],
      ['II. Program', ['c']],
      ['I. TOR', ['d']],  // kode dan kelompok tidak sejalan: judulnya muncul lagi, urutan item tetap
      ['', ['e', 'f']],
    ])
  })

  it('has no runs without items', () => {
    expect(sectionRuns([])).toEqual([])
  })
})


describe('opening reference documents', () => {
  const renstra: FoundReference = {
    code: 'R1', title: 'Renstra 2025-2029', section: 'Bab 1 > 6. Penyiaran', pages: [43, 44], document_id: 'doc-renstra',
    text: 'Bab 1 > 6. Penyiaran\nDisrupsi digital telah membawa tantangan.', cited: false,
  }

  it('looks for the text of a reference without the heading path written above it', () => {
    expect(referenceBody(renstra)).toBe('Disrupsi digital telah membawa tantangan.')
    expect(referenceBody({ ...renstra, section: 'Bab 2' })).toBe(renstra.text)  // another heading: the text as it is
    expect(referenceBody({ ...renstra, text: null })).toBe('')
  })

  it('opens a reference on its first page under its document and last heading', () => {
    const entry = referenceEvidence(renstra)

    expect(entry).toEqual({ source: 'reference_document', document_id: 'doc-renstra', page: 43,
                            quote: 'Disrupsi digital telah membawa tantangan.', section: 'Renstra 2025-2029 — 6. Penyiaran' })
    expect(referenceTitle(entry)).toBe('Renstra 2025-2029')
    expect(referenceEvidence({ ...renstra, section: null, pages: null }).section).toBe('Renstra 2025-2029')
    expect(referenceTitle({ source: 'reference_document' })).toBe('Dokumen acuan')
  })

  it('gives a reference quote without a page the first page of the reference it was taken from', () => {
    const other: FoundReference = { ...renstra, code: 'R2', pages: [60], text: 'Bab 1 > 6. Penyiaran\nKonten penyiaran tidak bersaing.' }
    const quote = (text: string, extra = {}) => ({ source: 'reference_document' as const, document_id: 'doc-renstra', quote: text, ...extra })

    const [cited, first, kept, tor, elsewhere] = withReferencePages(
      [quote('konten  penyiaran tidak bersaing'), quote('Tidak ada di acuan.'), quote('x', { page: 5 }), { source: 'tor', quote: 'x' },
       quote('x', { document_id: 'doc-lain' })], [renstra, other])!

    expect(cited.page).toBe(60)  // the reference whose text holds the quote
    expect(first.page).toBe(43)  // else the first reference of that document
    expect(kept.page).toBe(5)
    expect(tor.page).toBeUndefined()
    expect(elsewhere.page).toBeUndefined()
  })
})
