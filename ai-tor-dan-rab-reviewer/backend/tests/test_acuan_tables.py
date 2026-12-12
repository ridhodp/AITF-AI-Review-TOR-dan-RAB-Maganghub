"""Table rows become chunks with their section path (data is invented, not from dokumen-pendukung)."""
from types import SimpleNamespace

import openpyxl
import pytest
from docling_core.types.doc import (BoundingBox, DoclingDocument, ListGroup, ListItem, ProvenanceItem, SectionHeaderItem, Size,
                                    TableCell, TableData, TextItem)

from app.services.ingestion_data_acuan import docling
from app.services.ingestion_data_acuan.docling import _table_chunks, chunk_document, convert_pdf, promote_missed_headings
from app.services.ingestion_data_acuan.tables import table_rows
from app.services.ingestion_data_acuan.xlsx import xlsx_chunks

HEADER = [
    ["KODE", "KODE", "URAIAN", "TARGET", "TARGET", "UNIT"],
    ["KODE", "KODE", "URAIAN", "2026", "2027", "UNIT"],
]
BODY = [
    ["Program Taman Kota", "", "", "", "", ""],
    ["KEGIATAN 9001-Penghijauan", "", "", "", "", ""],
    ["SP 1", "SK.1", "01 - Meningkatnya ruang hijau", "", "", ""],
    ["IKP.1.1", "IKK.1.1", "01 - Persentase taman terawat", "0.7", "0.7", "Dinas Taman"],
    ["", "", "Output 1. Taman baru", "5 Taman", "5 Taman", "Dinas Taman"],
    ["SP 1", "SK.2", "02 - Meningkatnya kebersihan", "", "", ""],
    ["IKP.1.2", "IKK.2.1", "01 - Indeks kebersihan", "80", "85", "Dinas Taman"],
    ["KEGIATAN 9002-Penerangan", "", "", "", "", ""],
    ["SP 2", "SK.1", "01 - Meningkatnya penerangan", "", "", ""],
    ["IKP.2.1", "IKK.1.1", "01 - Persentase lampu menyala", "0.9", "0.95", "Dinas Lampu"],
]


def _rows(header, body):
    return [(path, text) for _, path, text in table_rows(header, body)]


def test_renstra_like_rows_carry_program_kegiatan_sasaran_and_indicator():
    rows = _rows(HEADER, BODY)

    assert len(rows) == 4  # section rows open levels instead of becoming chunks
    path, text = rows[0]
    assert path == ["Program Taman Kota", "KEGIATAN 9001-Penghijauan", "SP 1 SK.1 01 - Meningkatnya ruang hijau"]
    # Equal neighbouring targets are real values, kept per year.
    assert text == "KODE: IKP.1.1 IKK.1.1; URAIAN: 01 - Persentase taman terawat; TARGET 2026: 0.7; TARGET 2027: 0.7; UNIT: Dinas Taman"
    output_path, _ = rows[1]
    assert output_path[-1] == "IKP.1.1 IKK.1.1 01 - Persentase taman terawat"  # output row under its indicator
    assert rows[2][0][-1] == "SP 1 SK.2 02 - Meningkatnya kebersihan"  # next sasaran replaces the previous one
    assert rows[3][0][:2] == ["Program Taman Kota", "KEGIATAN 9002-Penerangan"]  # new kegiatan drops the old sasaran


def test_numbered_sections_nest_by_depth_and_split_header_columns_join():
    header = [["NO/URAIAN", "NO/URAIAN", "SATUAN", "BESARAN"]]
    body = [
        ["", "", "", ""],
        ["7.", "Honorarium Juri", "", ""],
        ["7.1.", "Lomba Tingkat Kota", "", ""],
        ["7.1.1", "Ketua Juri", "OJ", "Rp100"],
        ["7.1.2", "Anggota Juri", "OJ", "Rp80"],
        ["7.2.", "Lomba Tingkat Desa", "", ""],
        ["7.2.1", "Ketua Juri", "OJ", "Rp50"],
    ]
    rows = _rows(header, body)

    assert rows[0] == (["7. Honorarium Juri", "7.1. Lomba Tingkat Kota"],
                       "NO/URAIAN: 7.1.1 Ketua Juri; SATUAN: OJ; BESARAN: Rp100")
    assert rows[2][0] == ["7. Honorarium Juri", "7.2. Lomba Tingkat Desa"]


def test_xlsx_reads_visible_sheets_with_merged_header_and_formats(tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Program Taman"
    ws.append(["Matriks Kinerja Taman"])
    ws.merge_cells("A1:D1")
    ws.append(["URAIAN", "TARGET", None, "UNIT"])
    ws.append([None, 2026, 2027, None])
    ws.merge_cells("A2:A3")
    ws.merge_cells("B2:C2")
    ws.merge_cells("D2:D3")
    ws.append(["KEGIATAN 9001-Penghijauan", None, None, None])
    ws.merge_cells("A4:C4")
    ws.append(["Persentase taman terawat", 0.7, 0.75, "Dinas Taman"])
    ws["B5"].number_format = "0%"
    hidden = wb.create_sheet("Kerja")
    hidden.append(["RAHASIA", 1, 2, 3])
    hidden.sheet_state = "hidden"
    path = tmp_path / "renstra.xlsx"
    wb.save(path)

    chunks = xlsx_chunks(path)

    assert len(chunks) == 1
    chunk = chunks[0]
    assert chunk["headings"] == ["Program Taman", "Matriks Kinerja Taman", "KEGIATAN 9001-Penghijauan"]
    assert chunk["text"] == "URAIAN: Persentase taman terawat; TARGET 2026: 70%; TARGET 2027: 0.75; UNIT: Dinas Taman"
    assert chunk["page_numbers"] == [1]


def _cell(r, c, text, header=False, span=1):
    return TableCell(text=text, start_row_offset_idx=r, end_row_offset_idx=r + 1, start_col_offset_idx=c,
                     end_col_offset_idx=c + span, col_span=span, column_header=header)


def _add_table(doc, page, cells, num_rows, num_cols=3):
    prov = ProvenanceItem(page_no=page, bbox=BoundingBox(l=0, t=0, r=1, b=1), charspan=(0, 0))
    doc.add_table(data=TableData(num_rows=num_rows, num_cols=num_cols, table_cells=cells), prov=prov)


def test_docling_table_continuing_on_next_page_keeps_header_and_sections():
    doc = DoclingDocument(name="sbm")
    for page in (1, 2):
        doc.add_page(page_no=page, size=Size(width=1, height=1))
    doc.add_heading("Lampiran Satuan Biaya", level=1)
    _add_table(doc, 1, [
        _cell(0, 0, "URAIAN", True), _cell(0, 1, "SATUAN", True), _cell(0, 2, "BESARAN", True),
        _cell(1, 0, "3. Biaya Rapat", span=3),
        _cell(2, 0, "3.1 Konsumsi"), _cell(2, 1, "OH"), _cell(2, 2, "Rp10"),
    ], num_rows=3)
    _add_table(doc, 2, [_cell(0, 0, "3.2 Snack"), _cell(0, 1, "OH"), _cell(0, 2, "Rp5")], num_rows=1)

    chunks = _table_chunks(doc)

    assert [c["text"] for c in chunks] == ["URAIAN: 3.1 Konsumsi; SATUAN: OH; BESARAN: Rp10",
                                           "URAIAN: 3.2 Snack; SATUAN: OH; BESARAN: Rp5"]
    assert chunks[1]["headings"] == ["Lampiran Satuan Biaya", "3. Biaya Rapat"]
    assert [c["page_numbers"] for c in chunks] == [[1], [2]]


def test_title_row_goes_to_the_path_and_column_numbers_are_dropped():
    header = [["DAFTAR TARIF", "DAFTAR TARIF", "DAFTAR TARIF"], ["KOTA", "SATUAN (2)", "BESARAN"]]
    body = [["(1)", "(2)", "(3)"], ["Medan", "OH", "Rp5"]]

    assert _rows(header, body) == [(["DAFTAR TARIF"], "KOTA: Medan; SATUAN: OH; BESARAN: Rp5")]


def test_section_repeated_at_the_top_of_the_next_page_keeps_the_levels_under_it():
    header = [["URAIAN", "SATUAN", "BESARAN"]]
    stack = []
    list(table_rows(header, [["1. Honor", "", ""], ["1.1 Inti", "", ""], ["1.1.1 Ketua", "OK", "Rp10"]], stack))

    rows = [(path, text) for _, path, text in table_rows(header, [["1. Honor", "", ""], ["1.1.2 Anggota", "OK", "Rp5"]], stack)]

    assert rows == [(["1. Honor", "1.1 Inti"], "URAIAN: 1.1.2 Anggota; SATUAN: OK; BESARAN: Rp5")]


def test_docling_table_repeating_its_header_on_each_page_keeps_the_section_path():
    """SBM pattern: each page repeats the header, TableFormer splits NO/URAIAN into more columns on
    page 2, the column numbers are not flagged there, and a data row is flagged as header."""
    doc = DoclingDocument(name="sbm")
    for page in (1, 2):
        doc.add_page(page_no=page, size=Size(width=1, height=1))
    doc.add_heading("Lampiran", level=1)
    _add_table(doc, 1, [
        _cell(0, 0, "NO/URAIAN", True), _cell(0, 1, "SATUAN", True), _cell(0, 2, "BESARAN", True),
        _cell(1, 0, "(1)", True), _cell(1, 1, "(2)", True), _cell(1, 2, "(3)", True),
        _cell(2, 0, "1. Honorarium Panitia", span=3),
        _cell(3, 0, "1.1 Ketua"), _cell(3, 1, "OK"), _cell(3, 2, "Rp10"),
    ], num_rows=4)
    _add_table(doc, 2, [
        _cell(0, 0, "NO/URAIAN", True, span=3), _cell(0, 3, "SATUAN", True), _cell(0, 4, "BESARAN", True),
        _cell(1, 0, "(1)", span=3), _cell(1, 3, "(2)"), _cell(1, 4, "(3)"),
        _cell(2, 0, "1.2", True), _cell(2, 1, "Anggota", True, span=2), _cell(2, 3, "OK", True), _cell(2, 4, "Rp5", True),
    ], num_rows=3, num_cols=5)

    chunks = _table_chunks(doc)

    assert [c["text"] for c in chunks] == ["NO/URAIAN: 1.1 Ketua; SATUAN: OK; BESARAN: Rp10",
                                           "NO/URAIAN: 1.2 Anggota; SATUAN: OK; BESARAN: Rp5"]
    assert [c["headings"] for c in chunks] == [["Lampiran", "1. Honorarium Panitia"]] * 2
    assert [c["page_numbers"] for c in chunks] == [[1], [2]]


def test_docling_section_row_above_the_header_opens_the_path():
    doc = DoclingDocument(name="sbm")
    doc.add_page(page_no=1, size=Size(width=1, height=1))
    _add_table(doc, 1, [
        _cell(0, 0, "2."), _cell(0, 1, "TRANSPORTASI DARAT", span=3),
        _cell(1, 0, "NO", True), _cell(1, 1, "KOTA", True), _cell(1, 2, "TUJUAN (2)", True), _cell(1, 3, "BESARAN", True),
        _cell(2, 0, "2.1"), _cell(2, 1, "Medan"), _cell(2, 2, "Kab. Dairi"), _cell(2, 3, "Rp270"),
    ], num_rows=3, num_cols=4)

    [chunk] = _table_chunks(doc)

    assert chunk["headings"] == ["2. TRANSPORTASI DARAT"]
    assert chunk["text"] == "NO: 2.1; KOTA: Medan; TUJUAN: Kab. Dairi; BESARAN: Rp270"


class _TextChunker:
    """Stands in for HybridChunker (its tokenizer needs a download): one chunk per text item."""

    def chunk(self, doc):
        return [SimpleNamespace(text=t.text, meta=SimpleNamespace(doc_items=[t], headings=[])) for t in doc.texts]


def test_sbm_bas_documents_keep_their_text_but_not_their_table_rows(monkeypatch, tmp_path):
    monkeypatch.setattr(docling, "get_chunker", _TextChunker)
    doc = DoclingDocument(name="sbm")
    doc.add_page(page_no=1, size=Size(width=1, height=1))
    doc.add_text(label="text", text="Satuan biaya honorarium merupakan batas tertinggi.",
                 prov=ProvenanceItem(page_no=1, bbox=BoundingBox(l=0, t=0, r=1, b=1), charspan=(0, 0)))
    _add_table(doc, 1, [_cell(0, 0, "URAIAN", True), _cell(0, 1, "SATUAN", True), _cell(0, 2, "BESARAN", True),
                        _cell(1, 0, "Ketua"), _cell(1, 1, "OK"), _cell(1, 2, "Rp10")], num_rows=2)

    texts = [c["text"] for c in chunk_document(doc, "sbm.pdf", with_tables=False)]

    assert texts == ["Satuan biaya honorarium merupakan batas tertinggi."]
    assert len(chunk_document(doc, "sbm.pdf")) == 2  # other categories keep the table row

    workbook = openpyxl.Workbook()
    workbook.save(tmp_path / "sbm.xlsx")
    with pytest.raises(ValueError, match="K-28"):
        convert_pdf(tmp_path / "sbm.xlsx", "sbm_bas")


def _section_doc(heading, items, after="Isi bagian berikutnya."):
    """A heading, a list ending with `items` (marker, text), then a paragraph."""
    doc = DoclingDocument(name="renstra")
    doc.add_heading(heading, level=1)
    doc.add_text(label="text", text="Isi bagian sebelumnya.")
    group = doc.add_list_group()
    for marker, text in items:
        doc.add_list_item(text, enumerated=True, marker=marker, parent=group)
    doc.add_text(label="text", text=after)
    return doc


class _HeadingChunker:
    """Like HybridChunker for headings: each paragraph or list carries the last section heading."""

    def chunk(self, doc):
        heading = []
        for item, _ in doc.iterate_items(with_groups=True):
            if isinstance(item, SectionHeaderItem):
                heading = [item.text]
            elif isinstance(item, (TextItem, ListGroup)) and not isinstance(item, ListItem):
                text = item.text if isinstance(item, TextItem) else " ".join(c.resolve(doc).text for c in item.children)
                if text:
                    yield SimpleNamespace(text=text, meta=SimpleNamespace(doc_items=[], headings=heading))


def test_a_heading_read_as_the_last_list_item_labels_the_section_after_it(monkeypatch):
    monkeypatch.setattr(docling, "get_chunker", _HeadingChunker)
    doc = _section_doc("5. Pos dan Logistik", [("1)", "Perizinan pos tersebar di beberapa kementerian;"),
                                               ("2)", "Belum ada standar layanan minimum."), ("6.", "Penyiaran")],
                       after="Disrupsi digital telah membawa tantangan bagi industri penyiaran.")

    chunks = {c["text"]: c["headings"] for c in chunk_document(doc, "renstra.pdf", with_tables=False)}

    assert chunks["Disrupsi digital telah membawa tantangan bagi industri penyiaran."] == ["6. Penyiaran"]
    assert chunks["Perizinan pos tersebar di beberapa kementerian; Belum ada standar layanan minimum."] == ["5. Pos dan Logistik"]
    assert isinstance(doc.texts[-2], ListItem)  # the caller's document is left as Docling read it


def test_headings_closing_a_list_may_open_new_sequences_under_the_first():
    doc = _section_doc("1.2.1 Analisis Tren", [("a.", "Teknologi berkembang pesat."), ("1.2.2", "Permasalahan yang akan dihadapi"),
                                               ("A.", "Konektivitas Digital"), ("1.", "Broadband")])

    assert promote_missed_headings(doc) == ["1.2.2 Permasalahan yang akan dihadapi", "A. Konektivitas Digital", "1. Broadband"]
    assert {item.level for item in doc.texts if isinstance(item, SectionHeaderItem)} == {1}
    group = doc.groups[0]
    assert [c.resolve(doc).text for c in group.children] == ["Teknologi berkembang pesat."]
    body = [getattr(c.resolve(doc), "text", "list") for c in doc.body.children]
    assert body[body.index("list") + 1:] == [
        "1.2.2 Permasalahan yang akan dihadapi", "A. Konektivitas Digital", "1. Broadband", "Isi bagian berikutnya."]


def test_a_numbered_heading_continues_its_own_numbering_across_deeper_headings():
    doc = _section_doc("5. Pos dan Logistik", [])
    doc.add_heading("5.1 Rincian", level=2)
    group = doc.add_list_group()
    doc.add_list_item("Penyiaran", enumerated=True, marker="6.", parent=group)

    assert promote_missed_headings(doc) == ["6. Penyiaran"]
    assert doc.texts[-1].level == 1


@pytest.mark.parametrize("heading,items", [
    ("3. Tata Kelola", [("1)", "Butir."), ("6.", "Penyiaran")]),  # 6 does not continue 3
    ("5. Pos", [("6.", "Penyiaran"), ("a.", "Butir biasa sesudahnya")]),  # not at the end of the list
    ("5. Pos", [("6.", "Belum terdapat regulasi yang mengatur standar layanan minimum penyelenggara pos")]),  # too long
    ("5. Pos", [("6.", "Penyiaran belum diatur.")]),  # a sentence
    ("B. Ekosistem", [("c.", "Pengawasan Ruang Digital")]),  # lower-case marker: a sub-item
    ("Latar Belakang", [("1.", "Broadband")]),  # a list starting at 1 with no heading to continue
    ("5. Pos", [("6.", "Penyiaran"), ("3.", "Jaringan Khusus")]),  # after a heading only 1 or A opens a new sequence
    ("A. Hasil Penelaahan", [("B.", "Uraian ……………… (27)")]),  # a blank to fill in on a form
    ("A. Hasil Penelaahan", [("B.", "(27)")]),  # no words
])
def test_ordinary_list_items_stay_in_their_list(heading, items):
    doc = _section_doc(heading, items)

    assert promote_missed_headings(doc) == []
    assert all(isinstance(c.resolve(doc), ListItem) for c in doc.groups[0].children)


def test_a_list_item_holding_a_sub_list_stays_in_its_list():
    doc = _section_doc("5. Pos dan Logistik", [("6.", "Penyiaran")])
    item = doc.texts[-2]
    doc.add_list_item("Sub butir", marker="1)", parent=doc.add_list_group(parent=item))

    assert promote_missed_headings(doc) == []


def _law_doc(lines, heading="Pasal I", level=2):
    """A regulation heading, then plain lines as Docling read them."""
    doc = DoclingDocument(name="pmk")
    if heading:
        doc.add_heading(heading, level=level)
    for line in lines:
        doc.add_text(label="text", text=line)
    return doc


def test_a_pasal_read_as_plain_text_heads_its_article(monkeypatch):
    monkeypatch.setattr(docling, "get_chunker", _HeadingChunker)
    doc = _law_doc(["Beberapa ketentuan diubah sebagai berikut:", "Pasal 1",
                    "Dalam Peraturan Menteri ini yang dimaksud dengan:"])

    chunks = {c["text"]: c["headings"] for c in chunk_document(doc, "pmk.pdf", with_tables=False)}

    assert chunks["Dalam Peraturan Menteri ini yang dimaksud dengan:"] == ["Pasal 1"]
    assert chunks["Beberapa ketentuan diubah sebagai berikut:"] == ["Pasal I"]


@pytest.mark.parametrize("line,heading,level", [
    ("Pasal 118A", "Pasal I", 2),  # the level of the previous Pasal
    ("  BAB  IV ", "BAB III", 3),
    ("Bagian Kedua", None, 1),  # no heading of its kind yet: the first level
    ("Paragraf 2", "Pasal I", 1),
])
def test_regulation_headings_standing_alone_become_headings(line, heading, level):
    doc = _law_doc([line], heading=heading, level=3 if heading == "BAB III" else 2)

    assert promote_missed_headings(doc) == [" ".join(line.split())]
    assert doc.texts[-1].level == level


@pytest.mark.parametrize("line", [
    "sebagaimana dimaksud dalam Pasal 57",
    "Pasal 58 sebagaimana dimaksud dalam Pasal 57. berdasarkan: a. Angka Dasar",  # words after the heading
    "pasal 1",
    "Pasal",
    "BAB 4",
])
def test_lines_mentioning_a_pasal_stay_text(line):
    doc = _law_doc([line])

    assert promote_missed_headings(doc) == []
    assert not isinstance(doc.texts[-1], SectionHeaderItem)


def test_only_body_text_is_read_as_a_regulation_heading():
    doc = _law_doc([])
    doc.add_text(label="page_header", text="Pasal 3")

    assert promote_missed_headings(doc) == []
