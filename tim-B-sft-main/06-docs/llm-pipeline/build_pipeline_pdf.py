#!/usr/bin/env python3
"""Render the LLM pipeline explainer as a PDF. Requires reportlab."""
from __future__ import annotations

from pathlib import Path

from reportlab.graphics.shapes import Drawing, Line, Polygon, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    KeepTogether, PageBreak, Paragraph, Preformatted, SimpleDocTemplate, Spacer, Table, TableStyle,
)

OUT = Path(__file__).resolve().parent / "AITF-Pipeline-LLM.pdf"
FONTS = Path("/System/Library/Fonts/Supplemental")
pdfmetrics.registerFont(TTFont("Body", str(FONTS / "Arial Unicode.ttf")))
pdfmetrics.registerFont(TTFont("Bold", str(FONTS / "Arial Bold.ttf")))
pdfmetrics.registerFont(TTFont("Mono", "/System/Library/Fonts/Menlo.ttc", subfontIndex=0))

INK = colors.HexColor("#1F2328")
MUTED = colors.HexColor("#59636E")
LINE = colors.HexColor("#D0D7DE")
SHADE = colors.HexColor("#F6F8FA")
DONE = colors.HexColor("#1A7F37")
DEMO = colors.HexColor("#9A6700")
OUTSIDE = colors.HexColor("#6E7781")
ACCENT = colors.HexColor("#0969DA")

H1 = ParagraphStyle("h1", fontName="Bold", fontSize=20, leading=25, textColor=INK, spaceAfter=4)
H2 = ParagraphStyle("h2", fontName="Bold", fontSize=13.5, leading=18, textColor=INK, spaceBefore=12, spaceAfter=6)
H3 = ParagraphStyle("h3", fontName="Bold", fontSize=11, leading=15, textColor=INK, spaceBefore=8, spaceAfter=3)
BODY = ParagraphStyle("body", fontName="Body", fontSize=10, leading=14.5, textColor=INK, alignment=TA_LEFT, spaceAfter=5)
SMALL = ParagraphStyle("small", parent=BODY, fontSize=8.8, leading=12, textColor=MUTED)
CELL = ParagraphStyle("cell", parent=BODY, fontSize=8.8, leading=11.5, spaceAfter=0)
CELLB = ParagraphStyle("cellb", parent=CELL, fontName="Bold")
BULLET = ParagraphStyle("bullet", parent=BODY, leftIndent=12, bulletIndent=2, spaceAfter=2)
CODE = ParagraphStyle("code", fontName="Mono", fontSize=8, leading=10.5, textColor=INK,
                      backColor=SHADE, borderColor=LINE, borderWidth=0.5, borderPadding=6,
                      spaceBefore=4, spaceAfter=8)


def p(text, style=BODY):
    return Paragraph(text, style)


def bullets(items):
    return [Paragraph(item, BULLET, bulletText="•") for item in items]


def code(text):
    return Preformatted(text.strip("\n"), CODE)


def table(rows, widths, header=True):
    data = [[Paragraph(str(c), CELLB if header and r == 0 else CELL) for c in row] for r, row in enumerate(rows)]
    t = Table(data, colWidths=widths, repeatRows=1 if header else 0)
    style = [
        ("GRID", (0, 0), (-1, -1), 0.4, LINE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 3.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
    ]
    if header:
        style.append(("BACKGROUND", (0, 0), (-1, 0), SHADE))
    t.setStyle(TableStyle(style))
    return t


def pipeline_diagram(width):
    steps = [
        ("01-source-data", "TOR, RAB, acuan, checklist XLSX", OUTSIDE),
        ("A  Build korpus + checklist", "pypdf / docx / xlsx → chunk 180 kata", DEMO),
        ("B  Dataset Kaggle", "aitf-screening-corpus (privat)", DONE),
        ("C  Retrieval", "BM25 atau e5-small · channel TOR / REF / RAB", DEMO),
        ("D  Checklist adapter", "pengganti PostgreSQL", DEMO),
        ("E  Rakit input", "1 kriteria = 1 paket LLMInput", DONE),
        ("F  Prompt", "pertanyaan + rubrik + evidence ber-ID", DONE),
        ("G  Model", "Qwen2.5-3B 4-bit  /  DummyModel", DONE),
        ("H  Verifier", "kutipan exact, ID valid, role wajib", DONE),
        ("I  Orkestrasi", "S1: 6 kriteria · S2: kategori berurutan", DONE),
        ("J  Export", "screening1.json · screening2.json", DONE),
        ("ROCAN", "keputusan final oleh manusia", OUTSIDE),
    ]
    box_h, gap = 11.5 * mm, 3.2 * mm
    height = len(steps) * (box_h + gap) + 14 * mm
    d = Drawing(width, height)
    box_w = width * 0.70
    x = 0
    y = height - box_h
    for i, (title, sub, color) in enumerate(steps):
        d.add(Rect(x, y, box_w, box_h, rx=3, ry=3, fillColor=colors.white, strokeColor=color, strokeWidth=1.1))
        d.add(Rect(x, y, 2.2 * mm, box_h, fillColor=color, strokeColor=None))
        d.add(String(x + 5 * mm, y + box_h - 4.6 * mm, title, fontName="Bold", fontSize=9.2, fillColor=INK))
        d.add(String(x + 5 * mm, y + 2.4 * mm, sub, fontName="Body", fontSize=7.8, fillColor=MUTED))
        if i < len(steps) - 1:
            cx = x + box_w / 2
            d.add(Line(cx, y, cx, y - gap + 1, strokeColor=MUTED, strokeWidth=0.8))
            d.add(Polygon([cx - 1.4 * mm, y - gap + 1.6 * mm, cx + 1.4 * mm, y - gap + 1.6 * mm, cx, y - gap],
                          fillColor=MUTED, strokeColor=None))
        y -= box_h + gap

    lx, ly = box_w + 8 * mm, height - 6 * mm
    d.add(String(lx, ly, "Keterangan", fontName="Bold", fontSize=9, fillColor=INK))
    for j, (label, color) in enumerate([("Sudah jalan", DONE), ("Demo, nanti diganti", DEMO), ("Di luar Tim LLM", OUTSIDE)]):
        yy = ly - (j + 1) * 6 * mm
        d.add(Rect(lx, yy, 4 * mm, 4 * mm, fillColor=color, strokeColor=None))
        d.add(String(lx + 6 * mm, yy + 0.8 * mm, label, fontName="Body", fontSize=8.5, fillColor=INK))
    return d


def footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("Body", 8)
    canvas.setFillColor(MUTED)
    canvas.drawString(18 * mm, 10 * mm, "AITF · Pipeline LLM Screening 1 & 2 · 26 Oktober 2026")
    canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"{doc.page}")
    canvas.restoreState()


def build():
    doc = SimpleDocTemplate(str(OUT), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=16 * mm, bottomMargin=18 * mm,
                            title="AITF — Pipeline LLM Screening 1 & 2", author="Tim LLM AITF")
    W = A4[0] - 36 * mm
    s = []

    # --- Halaman 1: gambaran besar
    s += [p("Pipeline LLM — Screening 1 &amp; 2", H1),
          p("Penjelasan singkat untuk tim. Kondisi per 26 Oktober 2026.", SMALL),
          Spacer(1, 6)]
    s += [p("Masalahnya", H2),
          p("Biro Perencanaan mereviu TOR (Kerangka Acuan Kerja) dan RAB setiap Rincian Output (RO). "
            "Reviu memakai checklist: apakah TOR selaras dengan prioritas, apakah risikonya dijelaskan, "
            "apakah harga di RAB sesuai standar biaya, dan RO itu masuk kategori prioritas berapa.")]
    s += [p("Yang dikerjakan Tim LLM", H2),
          p("Membaca potongan dokumen yang relevan, menjawab satu butir checklist per sekali jalan, "
            "dan menyertakan kutipan persis dari dokumen sebagai bukti. Jawaban LLM selalu "
            "<b>kandidat</b>; keputusan final tetap di tangan reviewer manusia (ROCAN).")]
    s += [p("Dua jenis screening", H2),
          table([
              ["", "Screening 1", "Screening 2"],
              ["Tujuan", "Menilai kualitas substansi TOR/RAB", "Menentukan kategori prioritas RO"],
              ["Butir", "6 kriteria: II.A.1, II.C.1, II.C.2, IV.A.1, IV.B.1, IV.C.1", "12 pertanyaan: C01-Q2 … C12-Q2"],
              ["Jawaban", "PASS · NOT_PASS · INSUFFICIENT_EVIDENCE", "MATCH · NO_MATCH · INSUFFICIENT_EVIDENCE"],
              ["Hasil akhir", "Status per kriteria + kutipan", "Kategori 1, 2, 3, 4, atau 0 (perlu reviu manual)"],
          ], [24 * mm, (W - 24 * mm) / 2, (W - 24 * mm) / 2])]
    s += [p("Batas tanggung jawab", H2),
          p("Tim LLM <b>tidak</b> mengekstrak PDF untuk produksi, tidak menentukan Top-K, tidak mengakses "
            "Qdrant atau PostgreSQL langsung, tidak menghitung ulang SBM/BAS, dan tidak memberi keputusan final. "
            "Bagian-bagian itu milik tim ingestion, retrieval, dan backend. Untuk demo, sebagian sementara "
            "kami gantikan sendiri (ditandai kuning di diagram).")]
    s.append(PageBreak())

    # --- Halaman 2: diagram
    s += [p("Alur dari dokumen sampai hasil", H2), Spacer(1, 4), pipeline_diagram(W)]
    s.append(PageBreak())

    # --- Halaman 3: tahap data
    s += [p("Tahap A–D: menyiapkan bahan", H2)]
    s += [p("A. Korpus", H3),
          p("Dokumen di <font name='Mono' size='8.6'>01-source-data</font> dipecah jadi potongan (chunk) ±180 kata, "
            "overlap 30 kata. Tiap chunk diberi <i>role</i> sesuai asalnya."),
          table([
              ["Role", "Dokumen", "Chunk"],
              ["TOR", "TOR pilot (masked)", "11"],
              ["RAB", "10 RAB (masked)", "241"],
              ["REFERENCE", "PMK 41/2026, Lampiran Renstra, draft Kepmen, SBM 2026, Kode Akun Standar", "9.762"],
              ["REFERENCE", "8 kluster PKPN — PDF hasil scan, belum bisa dibaca", "0"],
          ], [24 * mm, W - 44 * mm, 20 * mm]),
          p("RPJMN dan RKP sengaja tidak dimasukkan sesuai arahan biro.", SMALL)]
    s += [p("A'. Checklist", H3),
          p("Pertanyaan dan rubrik dibaca langsung dari <font name='Mono' size='8.6'>Checklist Reviu Analisis (1).xlsx</font>, "
            "bukan ditulis ulang manual. Setiap kriteria punya daftar <i>role wajib</i>: dokumen apa yang "
            "harus dikutip agar jawaban sah."),
          table([
              ["Kriteria", "Isi singkat", "Wajib kutip dari"],
              ["II.A.1", "Selaras dengan PN/PKPN/Renstra/direktif", "TOR + REFERENCE"],
              ["II.C.1", "RO dijelaskan dengan 5W+1H", "TOR"],
              ["II.C.2", "Ada manajemen risiko + mitigasi", "TOR + REFERENCE"],
              ["IV.A.1", "RAB menjabarkan kebutuhan TOR", "TOR + RAB"],
              ["IV.B.1", "Kode akun sesuai BAS", "RAB + REFERENCE"],
              ["IV.C.1", "Harga satuan tidak melebihi SBM", "RAB + REFERENCE"],
              ["C01–C12", "Pertanyaan kategori Screening 2", "TOR"],
          ], [22 * mm, W - 62 * mm, 40 * mm])]
    s += [p("B. Dataset Kaggle", H3),
          p("Korpus + checklist diunggah sebagai dataset privat <font name='Mono' size='8.6'>raissamarva/aitf-screening-corpus</font> "
            "dan otomatis terpasang ke notebook.")]
    s += [p("C–D. Retrieval dan checklist", H3),
          p("Untuk setiap butir, sistem mencari potongan paling relevan di tiga jalur terpisah: "
            "TOR (5 teratas), acuan (6 teratas), RAB (4 teratas, hanya bila dibutuhkan). "
            "Mode cepat memakai BM25 (pencocokan kata); mode Qwen memakai embedding "
            "<font name='Mono' size='8.6'>multilingual-e5-small</font>. Di produksi, jalur ini diganti Top-K API dan PostgreSQL.")]
    s.append(PageBreak())

    # --- Halaman 4: LLM dan verifier
    s += [p("Tahap E–H: model menjawab, verifier memeriksa", H2)]
    s += [p("E–F. Satu kriteria, satu prompt", H3),
          p("Paket berisi pertanyaan, rubrik, dan evidence yang masing-masing punya ID. "
            "Model diminta menjawab dalam JSON dan hanya boleh memakai ID yang tersedia. "
            "Data kunci jawaban (ground truth) tidak pernah masuk prompt.")]
    s += [p("G. Model", H3),
          table([
              ["Mode", "Dipakai untuk", "Kebutuhan"],
              ["DummyModel", "Uji alur tanpa GPU. Mengutip 25 kata pertama evidence. Bukan keputusan.", "Tidak ada"],
              ["Qwen2.5-3B-Instruct (4-bit)", "Jawaban asli", "GPU, HF_TOKEN di Kaggle Secret, lisensi disetujui"],
          ], [44 * mm, W - 100 * mm, 56 * mm])]
    s += [p("H. Verifier — kenapa penting", H3),
          p("LLM bisa mengarang. Verifier menolak jawaban yang tidak bisa dibuktikan:"),
          *bullets([
              "Setiap kutipan harus <b>persis</b> ada di teks evidence (maks. 40 kata).",
              "ID evidence harus dari daftar yang diberikan.",
              "PASS/NOT_PASS wajib punya kutipan dari <b>semua</b> role wajib (misal IV.A.1 harus mengutip TOR dan RAB).",
              "NOT_PASS wajib disertai rekomendasi.",
              "MATCH di Screening 2 tanpa kutipan dianggap tidak sah.",
          ]),
          p("Jika gagal, model diberi satu kesempatan memperbaiki. Masih gagal, hasilnya ditandai "
            "<font name='Mono' size='8.6'>VERIFICATION_FAILED</font>, bukan diterima.")]
    s += [p("Dua kolom status", H3),
          p("Masalah teknis dan masalah substansi dipisah agar tidak tertukar:"),
          table([
              ["status", "technical_status", "Artinya"],
              ["PASS / NOT_PASS / MATCH / NO_MATCH", "kosong", "Jawaban kandidat yang sah"],
              ["INSUFFICIENT_EVIDENCE", "kosong", "Bukti di dokumen memang kurang"],
              ["kosong atau INSUFFICIENT_EVIDENCE", "MODEL_ERROR / PARSE_FAILED / VERIFICATION_FAILED", "Sistem gagal; perlu dicek, bukan kesimpulan"],
          ], [52 * mm, 62 * mm, W - 114 * mm])]
    s.append(PageBreak())

    # --- Halaman 5: orkestrasi S2 + hasil
    s += [p("Tahap I: urutan Screening 2", H2),
          p("Kategori diperiksa berurutan. Begitu satu kelompok ada yang MATCH, kelompok berikutnya tidak diperiksa."),
          table([
              ["Kategori", "Pertanyaan", "Contoh"],
              ["1", "C01–C03", "Prioritas Nasional/PKPN, belanja operasional wajib, layanan publik"],
              ["2", "C04–C10", "Operasional & maintenance, PNBP, multiyears, dukungan manajemen, Inpres/Perpres, direktif menteri"],
              ["3", "C11", "Program prioritas kementerian"],
              ["4", "C12", "Tidak terkait langsung dengan prioritas (fallback)"],
          ], [20 * mm, 26 * mm, W - 46 * mm]),
          Spacer(1, 4),
          code("""
for kategori in 1, 2, 3, 4:
    periksa semua pertanyaan di kelompok
    ada MATCH            -> rekomendasi = kategori ini, berhenti
    ada INSUFFICIENT     -> catat, lanjut ke kelompok berikutnya

tidak ada MATCH sama sekali:
    tanpa INSUFFICIENT   -> Kategori 4
    ada INSUFFICIENT     -> Kategori 0 (reviewer harus cek manual)
"""),
          p("Aturan penting: kalau bukti kurang atau sistem gagal, RO <b>tidak</b> otomatis dilempar ke Kategori 4.")]
    s += [p("Hasil run terakhir di Kaggle", H2),
          p("Data nyata, model dummy (kernel versi 5). Tujuannya membuktikan alur jalan, bukan menilai kualitas jawaban.", SMALL),
          table([
              ["Kriteria", "Status", "Kutipan"],
              ["II.A.1", "INSUFFICIENT_EVIDENCE", "1"],
              ["II.C.1", "PASS", "1"],
              ["II.C.2", "INSUFFICIENT_EVIDENCE", "1"],
              ["IV.A.1", "INSUFFICIENT_EVIDENCE", "1"],
              ["IV.B.1", "INSUFFICIENT_EVIDENCE", "0"],
              ["IV.C.1", "INSUFFICIENT_EVIDENCE", "0"],
          ], [30 * mm, W - 55 * mm, 25 * mm]),
          Spacer(1, 4),
          p("Screening 2: Kategori 1 (dasar: C01-Q2 MATCH). Kategori 2–4 dilewati sesuai aturan."),
          p("Banyak INSUFFICIENT karena dummy hanya mengambil potongan pertama tiap jalur dan TOR pilot hanya 11 chunk. "
            "Tidak ada kegagalan teknis.", SMALL)]
    s.append(PageBreak())

    # --- Halaman 6: status & next
    s += [p("Status dan langkah berikutnya", H2),
          table([
              ["Bagian", "Status"],
              ["Modul Python (04-llm/src) + 68 test", "Selesai"],
              ["Notebook Kaggle mandiri + dataset privat", "Selesai"],
              ["Run Kaggle data nyata, model dummy", "Selesai"],
              ["Run Kaggle dengan Qwen", "Menunggu HF_TOKEN + GPU"],
              ["Evaluasi kualitas jawaban Qwen", "Belum"],
              ["Top-K API dari tim retrieval", "Menunggu tim lain"],
              ["PostgreSQL (checklist, RAB terstruktur, rule SBM/BAS)", "Menunggu tim lain"],
          ], [W - 50 * mm, 50 * mm])]
    s += [p("Yang diganti saat produksi", H3),
          table([
              ["Sekarang (demo)", "Nanti (produksi)", "Pemilik"],
              ["build_corpus.py", "Docling → Qdrant", "Tim ingestion"],
              ["CorpusRetrievalAdapter", "Top-K TOR/acuan API", "Tim retrieval"],
              ["ChecklistDatabaseAdapter", "PostgreSQL", "Backend"],
              ["DummyModel", "QwenModel di GPU", "Tim LLM"],
              ["File JSON", "Simpan ke DB → ROCAN", "Backend"],
          ], [W / 3, W / 3, W / 3]),
          p("Logika screening, prompt, dan verifier tidak perlu diubah selama tim lain mengikuti interface "
            "<font name='Mono' size='8.6'>RetrievalAdapter</font> dan <font name='Mono' size='8.6'>DatabaseAdapter</font>.")]
    s += [p("Masih perlu disepakati", H3),
          *bullets([
              "Konfirmasi <font name='Mono' size='8.6'>C04-Q3</font> di ground truth = <font name='Mono' size='8.6'>C04-Q2</font> di checklist.",
              "Mapping resmi kriteria ke query retrieval.",
              "Cara memilih baris RAB yang relevan dan versi dokumen (TOR dan RAB harus dari reviu yang sama).",
              "Nilai Top-K dan model final untuk deployment.",
          ])]
    s += [p("Cara mencoba", H3),
          *bullets([
              "Buka notebook <font name='Mono' size='8.6'>raissamarva/aitf-demo-screening-dummy</font> di Kaggle.",
              "Mode dummy: langsung Run All, tanpa GPU.",
              "Mode Qwen: tambah Secret <font name='Mono' size='8.6'>HF_TOKEN</font>, pilih GPU T4, set <font name='Mono' size='8.6'>RUN_QWEN = True</font>, Run All.",
              "Detail: <font name='Mono' size='8.6'>04-llm/notebooks/KAGGLE_SETUP.md</font> dan <font name='Mono' size='8.6'>06-docs/llm-pipeline/07-pipeline-end-to-end.md</font>.",
          ])]

    doc.build(s, onFirstPage=footer, onLaterPages=footer)
    print(OUT)


if __name__ == "__main__":
    build()
