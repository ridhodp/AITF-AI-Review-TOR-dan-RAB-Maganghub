# TOR Parser

Pipeline untuk mengekstrak dokumen **Term of Reference / Kerangka Acuan Kerja (TOR)** dan **Rencana Anggaran Biaya (RAB)** dari berkas **DOCX / XLSX / PDF / gambar** menjadi Markdown terstruktur, lalu memeriksa **kelengkapan** isinya secara otomatis berdasarkan aturan yang mengacu pada **PMK 41/2026**.

Proyek ini terdiri dari dua tahap utama:

1. **Ekstraksi** — `tor_extractor.ipynb` mengubah dokumen sumber (native maupun hasil scan) menjadi file `.md` yang rapi dan konsisten.
2. **Pengecekan kelengkapan** — `cek_kelengkapan_tor_rab.ipynb` membaca hasil ekstraksi tersebut dan mencocokkannya terhadap daftar kriteria di `rules/rules_config.json` untuk menentukan status **LOLOS / TIDAK / MANUAL** setiap poin TOR (Bagian I) dan RAB (Bagian IV).

> Repo ini adalah cakupan kerja **Tim 1**: kelengkapan format TOR (Bagian I) dan RAB (Bagian IV). Kriteria Bagian III (kualitas program) dan Bagian V (kesesuaian RAB terhadap TOR & ketentuan lain) ada di `rules_config.json` sebagai referensi bersama, tetapi digunakan dan diimplementasikan oleh **Tim 2**.

## Struktur Folder

```
tor-parser/
├── tor_extractor.ipynb          # Notebook utama: ekstraksi dokumen -> Markdown
├── cek_kelengkapan_tor_rab.ipynb# Notebook: cek kelengkapan Markdown vs rules_config.json
├── rules/
│   └── rules_config.json        # Daftar kriteria kelengkapan & kategorisasi RO
├── sample_docs/                 # Contoh dokumen TOR/RAB (.docx) untuk uji coba ekstraksi
├── output_md/                   # Hasil ekstraksi (.md) dari sample_docs/
└── hasil_cek/                   # Laporan kelengkapan (.json & .md) hasil cek_kelengkapan_tor_rab.ipynb
```

## Alur Kerja

```
DOCX/XLSX/PDF/gambar  ──(tor_extractor.ipynb)──>  output_md/*.md  ──(cek_kelengkapan_tor_rab.ipynb)──>  hasil_cek/*.{json,md}
                                                         ▲
                                              rules/rules_config.json
```

### 1. Ekstraksi Dokumen — `tor_extractor.ipynb`

Mengubah dokumen sumber menjadi Markdown terstruktur (front-matter YAML + heading + tabel GFM), dengan dukungan:

- **Parser DOCX** (`python-docx`) — urutan paragraf/tabel terjaga, merged cell, gambar di badan & di dalam sel tabel, text box, kop/header.
- **Parser XLSX** (`openpyxl`) — merged cell, deteksi region tabel per sheet, gambar tertanam.
- **Parser PDF** (`pdfplumber` + `PyMuPDF`) — membedakan halaman native vs hasil scan, tabel native, gambar tertanam, serta **penggabungan tabel yang terpotong antar halaman**.
- **OCR** (`pytesseract`) untuk halaman/gambar hasil scan, termasuk deteksi tabel bergaris maupun tanpa garis, dan **deteksi tanda tangan** (baik sebagai gambar mandiri maupun di sekitar teks "NIP").

Semua parser menghasilkan struktur `Block` yang seragam (heading, paragraph, table, signature, image) sehingga proses konversi ke Markdown cukup ditulis sekali. Hasil akhirnya disimpan ke folder `output_md/`, lengkap dengan front-matter berisi metadata (jumlah tabel, blok OCR, status deteksi tanda tangan, dsb).

Cara pakai singkat:

1. Install dependensi (lihat [Prasyarat](#prasyarat--instalasi)).
2. Atur konfigurasi (`CFG`, path Tesseract) pada sel konfigurasi.
3. Jalankan sel batch ekstraksi:
   ```python
   report = batch_extract("sample_docs", "output_md")
   ```
4. Cek hasil `.md` pada sel pratinjau, atau buka langsung file di `output_md/`.

### 2. Pengecekan Kelengkapan — `cek_kelengkapan_tor_rab.ipynb`

Membaca file Markdown hasil ekstraksi lalu menjalankan detektor berbasis **regex/sinonim** untuk setiap kriteria pada:

- **Bagian I — Kelengkapan TOR** *(cakupan Tim 1)* — 24 kriteria, mis. Kementerian/Lembaga, Program, Sasaran Kegiatan, KRO/RO, Latar Belakang, Dasar Hukum, Strategi Pencapaian Keluaran, Manajemen Risiko, Tanda Tangan, NIP, dst.
- **Bagian IV — Kelengkapan RAB** *(cakupan Tim 1)* — 12 kriteria serupa untuk dokumen RAB

Setiap kriteria diberi status:

| Status   | Arti                                            |
| -------- | ----------------------------------------------- |
| `LOLOS`  | Ada indikasi kuat informasi tersedia            |
| `TIDAK`  | Tidak ditemukan indikasi informasi              |
| `MANUAL` | Indikasi lemah/ambigu, perlu verifikasi manusia |

Hasil pengecekan ditampilkan sebagai tabel ringkasan (persentase kelengkapan per bagian + daftar item yang perlu diperbaiki beserta `feedback_revisi`), lalu disimpan ke `hasil_cek/` dalam dua format: `*.json` (data lengkap) dan `*.md` (laporan ringkas siap baca).

Cara pakai singkat:

1. Pastikan file `.md` yang ingin dicek sudah ada di `output_md/`.
2. Atur daftar `TARGET_FILES` pada sel konfigurasi (kosongkan untuk memproses semua file di `output_md/`).
3. Jalankan seluruh sel; laporan otomatis tersimpan ke folder `hasil_cek/`.

## Aturan Kelengkapan — `rules/rules_config.json`

Berisi dua kelompok aturan:

- **`screening_satu_format_dan_substansi`** — daftar kriteria kelengkapan format & substansi, terbagi menjadi beberapa bagian (`section_code`):
  - **I** — Kelengkapan TOR — **Tim 1** (diimplementasikan di repo ini)
  - **III** — Kualitas Program (keselarasan RPJMN/RKP/Renstra, kerangka logis, 5W+1H) — **Tim 2**
  - **IV** — Kelengkapan RAB — **Tim 1** (diimplementasikan di repo ini)
  - **V** — Kesesuaian RAB terhadap TOR & ketentuan lain (BAS, SBM) — **Tim 2**

  Setiap item memuat `pertanyaan`, `kriteria_kode`, `kriteria_lolos` (definisi lolos), `sumber_regulasi`, dan `feedback_revisi` (saran perbaikan jika tidak lolos).

- **`screening_dua_kategorisasi_ro`** — 12 kriteria untuk mengkategorikan Rincian Output (RO) ke dalam **Kategori 1–4** (mis. prioritas nasional, belanja operasional wajib, layanan publik esensial, program prioritas kementerian, dsb.).

File `rules_config.json` dipakai bersama oleh kedua tim. Repo ini (Tim 1) hanya mengimplementasikan detektor otomatis untuk bagian **I** dan **IV** di `cek_kelengkapan_tor_rab.ipynb`. Bagian **III**, **V**, dan `screening_dua_kategorisasi_ro` adalah cakupan **Tim 2** dan tidak diproses oleh notebook di repo ini.

## Prasyarat & Instalasi

Dependensi Python:

```bash
pip install python-docx openpyxl pdfplumber pymupdf opencv-python-headless pytesseract pillow numpy reportlab
```

Tesseract OCR adalah binary sistem (bukan pip), diperlukan untuk memproses halaman/gambar hasil scan:

- **Linux**: `sudo apt-get install -y tesseract-ocr tesseract-ocr-ind`
- **Windows**: unduh installer dari [UB-Mannheim Tesseract](https://github.com/UB-Mannheim/tesseract/wiki), lalu sesuaikan path `TESSERACT_CMD` pada sel konfigurasi `tor_extractor.ipynb`.

Paket bahasa Indonesia (`ind`) untuk Tesseract sangat disarankan agar OCR dokumen berbahasa Indonesia lebih akurat.

## Data Uji

- `sample_docs/` dan `Data Dummy/` berisi contoh dokumen TOR/RAB dummy (per sektor: Kesehatan, Pendidikan, Pertanian, Perhubungan, LHK) untuk mencoba pipeline ekstraksi tanpa dokumen asli.
- `output_md/` berisi contoh hasil ekstraksi dari dokumen-dokumen tersebut, yang bisa langsung dipakai untuk mencoba `cek_kelengkapan_tor_rab.ipynb` tanpa perlu menjalankan ekstraksi ulang.

## Catatan

- `Miko_Coba_1.ipynb` adalah notebook eksperimen/prototipe awal (konversi Excel aturan ke JSON, percobaan awal deteksi tanda tangan) yang menjadi cikal bakal `tor_extractor.ipynb` dan `rules/rules_config.json`. Notebook ini dipertahankan sebagai referensi historis, bukan bagian dari alur kerja utama.
