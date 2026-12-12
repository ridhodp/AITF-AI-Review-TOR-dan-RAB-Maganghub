# Kontrak Ekstraksi Tim A: `extract()`

| Atribut | Nilai |
|---|---|
| Versi | 2.0 (usulan Tim 2, disusun dari keluaran nyata Tim A per 23 November 2026) |
| Pemilik | Tim A (modul `app.services.ingestion_tor_rab`); Tim 2 (aplikasi) membaca |
| Menggantikan | `schemas/team1-extraction.schema.json` v1.0 dan bagian format dari `schemas/team1-format-check.schema.json` |
| Status bagian | **[Disepakati]** = sudah ada pada keluaran Tim A. **[Usulan]** = rancangan Tim 2 yang perlu diiyakan Tim A. **[Terbuka]** = belum diputuskan. |

Dokumen ini ada dua fungsi: **kontrak** yang dipakai Tim A saat menyerahkan hasil, dan **bahan belajar** bagi yang baru memahami bagaimana dua modul berbeda disambungkan. Bagian bertanda "Bahan belajar" menjelaskan alasannya, bukan aturannya.

---

## 1. Gambaran satu halaman

```
 PDF TOR + PDF RAB                                 Aplikasi (Tim 2)
        │                                                 │
        ▼                                                 ▼
 extract(tor_path, rab_path)  ──── dict ────►  adapter memeriksa bentuknya (documents.py)
   (modul Tim A, di dalam proses worker)                   │
        │                                                  ├─ TOR  → bagian per judul → LLM Tim A (I.M–I.R) / LLM Tim B
        ├─ "tor"          daftar bagian                    ├─ RAB  → item anggaran → LLM Tim B (IV.A) dan pemeriksaan hitungan
        ├─ "rab"          pohon anggaran                   └─ Lapis A → hasil butir format rule-based
        └─ "format_check" hasil butir berbasis aturan
```

- `extract()` dipanggil **langsung dari Python** oleh worker (bukan lewat HTTP), satu kali per pengajuan.
- Argumen opsional ketiga, `tables`, berisi tabel SBM/BAS yang dipakai IV.B/IV.C: versi yang diaktifkan ROCAN di halaman
  Dokumen Acuan, selebihnya JSON bawaan (`app/services/reference_tables`). Versi yang dipakai tercatat di
  `review_runs.provenance.reference_tables`.
- Aplikasi **tidak** bergantung pada detail internal Tim A. Yang dijanjikan hanya bentuk dict di bawah ini.
- Bentuk yang tidak sesuai ditolak di perbatasan (`ExtractionFormatError`), supaya kesalahan terlihat di satu tempat dan bukan sebagai hasil review yang aneh beberapa tahap kemudian.

> **Bahan belajar: apa itu kontrak antar-modul?** Dua tim menulis kode terpisah yang harus bertemu di satu titik. Titik itu (nama fungsi, bentuk data, perilaku saat gagal) ditulis sekali, dan kedua sisi menguji dirinya terhadap tulisan itu. Selama kontraknya sama, tiap tim bebas mengubah isi dapurnya. Kontrak yang baik menyebut juga hal yang **tidak** dijanjikan, supaya tidak ada yang mengandalkan kebetulan.

---

## 2. Fungsi `extract`

```python
from app.services.ingestion_tor_rab import extract

result = extract(tor_path="/tmp/tor.pdf", rab_path="/tmp/rab.pdf")
```

| Parameter | Isi |
|---|---|
| `tor_path` | Path lokal berkas PDF TOR (salinan sementara dari storage aplikasi). |
| `rab_path` | Path lokal berkas PDF RAB. Boleh juga XLSX bila parser RAB mendukungnya **[Terbuka]**. |

### Nilai kembalian

| Kunci | Tipe | Wajib | Status | Keterangan |
|---|---|---|---|---|
| `schema_version` | `str` | ya | [Usulan] | `"2.0"`. Naik mayor bila bentuk berubah tidak kompatibel. Aplikasi menolak mayor yang tidak dikenal. |
| `tor` | `list \| None` | ya | [Disepakati] | Daftar bagian TOR (§3). `None` bila TOR gagal diekstrak. |
| `rab` | `dict \| None` | ya | [Disepakati] | Pohon anggaran RAB (§4). `None` bila RAB gagal diekstrak. |
| `format_check` | `dict \| None` | ya | [Usulan] | Hasil butir berbasis aturan (§5). `None` bila tidak tersedia (mis. jalur cadangan). |
| `extraction_path` | `str` | ya | [Usulan] | `"team1"` (jalur utama) atau `"docling_fallback"`. Dicatat pada hasil review. |
| `warnings` | `list[str]` | ya | [Usulan] | Catatan untuk ROCAN/pengembang. Boleh kosong, tetapi kuncinya ada. |
| `identitas` | `dict \| None` | tidak | Ada | Identitas RO yang **tertulis di TOR**: `program`, `kegiatan`, `klasifikasi_rincian_output`, `rincian_output`, `volume`, `satuan` (teks; isian kosong tidak ditulis). Dipakai prompt LLM Tim B di samping identitas Master RO. Diisi `tima.py` dari isian Tim A `I.C`, `I.F`, `I.I`, `I.J`, `I.K`, `I.L`. Bukan objek → hasil ekstraksi ditolak. |
| `tor_halaman` | `list \| None` | tidak | Ada | Teks TOR per halaman fisik: `[{"halaman": int, "teks": str}]`, dari blok ekstraktor Tim A (tabel ditulis di setiap halaman yang dilaluinya). Dipakai aplikasi untuk mencari halaman awal setiap kutipan bukti TOR (petunjuk untuk tombol "Lihat di dokumen"; penampil PDF mencari ulang di PDF asli dan membuka halaman tempat sorotannya ditemukan). Bentuk lain ditolak. |
| `rab_halaman` | `list \| None` | tidak | Ada | Teks RAB per halaman fisik, bentuk sama dengan `tor_halaman`, dari lapisan teks PDF RAB (halaman tanpa teks dilewati; `None`/tidak ada bila PDF tidak berteks). Dipakai aplikasi untuk mencari halaman kutipan bukti RAB yang tidak membawa `halaman` dari Tim A (identitas, penandatangan), dengan cara yang sama dengan TOR. Bentuk lain ditolak. |
| `tim_a` | `dict \| None` | tidak | Ada | Bahan penilaian I.M–I.R persis seperti pipeline Tim A (`tor_rab_checklist.build_units`), disusun `tima.py`: `unit` = `[{"kode": ["I.M.2", "I.M.3", "I.M.1"], "pesan": str}]` (pesan user yang sama dengan data latih; pesan I.Q tanpa blok "Data Pembanding RAB", yang ditambahkan aplikasi dari alokasi dana RAB), `butir` = per kode I.M.1–I.R `{label, label_ditemukan, ada, terisi, di_dalam_induk}` untuk aturan gabungan Tim A (`merge_results`), dan `biaya_tor` (total biaya bagian Biaya, `int` atau `null`). Tanpa kunci ini, aplikasi menyusun prompt I.M–I.R dari `tor`. Bentuk lain ditolak. |

### Kegagalan

| Keadaan | Perilaku yang diharapkan |
|---|---|
| Satu dokumen gagal, yang lain berhasil | Kembalikan hasilnya; dokumen yang gagal bernilai `None`, alasannya di `warnings`. Butir yang bergantung padanya menjadi `Terjadi Kesalahan pada proses`; butir lain tetap dinilai. |
| Kedua dokumen gagal, atau berkas tidak bisa dibuka | **Lempar exception.** Aplikasi menandai review `gagal` dan ROCAN dapat mencoba ulang (`retry-review`). |
| Dokumen terbaca tetapi isinya bukan TOR/RAB | Bukan error sistem: kembalikan `None` untuk dokumen itu dan jelaskan di `warnings`. |

### Aturan yang tidak boleh dilanggar

1. Jangan memakai atau menyimpan identitas pengguna (NIP, nama, email). Modul hanya melihat dua path berkas.
2. Tidak ada efek samping di luar berkas sementara: tidak menulis ke database atau Qdrant. `extract()` harus aman dipanggil ulang dengan masukan yang sama (hasilnya boleh berbeda hanya karena versi parser).
3. Yang tidak dapat diekstrak **dicatat**, tidak dikarang. Mengisi nilai tebakan lebih berbahaya daripada kosong, karena review menilai teks itu sebagai fakta dokumen.
4. Pemilihan jalur utama atau cadangan sepenuhnya urusan modul; pemanggil hanya membaca `extraction_path`.
5. `index()` tidak dipanggil aplikasi (PRD K-27) dan boleh dihapus dari modul.

> **Bahan belajar: mengapa idempoten dan tanpa efek samping?** Worker Celery bisa mengulang tugas (mati di tengah jalan, `retry-review`). Fungsi yang aman diulang membuat pengulangan itu tidak berbahaya. Fungsi yang menulis ke database sendiri akan membuat data ganda atau setengah jadi saat diulang.

---

## 3. Format TOR (`tor`) [Disepakati]

Daftar objek berurutan sesuai urutan dokumen. Tiap objek:

| Field | Tipe | Keterangan |
|---|---|---|
| `section_title` | `str` | Judul bagian apa adanya dari dokumen, mis. `"Kurun Waktu Pencapaian Keluaran"` atau `"E. Biaya dan sumber anggaran"`. |
| `context` | `str` | Isi bagian. Paragraf apa adanya; tabel sebagai markdown di antara `[table]` dan `[/table]`. |

Contoh lengkap: [`examples/team-a/tor.example.json`](examples/team-a/tor.example.json). Potongannya:

```json
[
  {"section_title": "Latar Belakang",
   "context": "## a. Dasar Hukum\n\n1) Peraturan Menteri ...\n\n## b. Gambaran Umum\n\nKegiatan ini menghasilkan 24 laporan ..."},
  {"section_title": "Dasar Hukum",   "context": "1) Peraturan Menteri ..."},
  {"section_title": "Kurun Waktu Pencapaian Keluaran",
   "context": "[table]\n| No | Rincian Aktivitas | Bulan ke (2026) |\n| --- | --- | --- |\n| 1 | Persiapan Awal |  |\n|  | 1. Penyusunan TOR | 1 |\n[/table]"}
]
```

### Aturan

1. **Bab induk memuat teks anaknya.** `Latar Belakang` berisi `## a. Dasar Hukum` dan `## b. Gambaran Umum`, dan kedua anak itu **juga** muncul sebagai record sendiri. Ini disengaja dan sekarang dipakai aplikasi: LLM Tim A menilai bab induk persis seperti data latihnya, sedangkan LLM Tim B bisa memakai anak saja. Aplikasi membuang duplikat sendiri (lihat tabel di bawah); Tim A tidak perlu mengubahnya.
2. Sub-bagian di dalam induk ditandai `## ` (markdown) pada baris sendiri.
3. Tabel: baris pertama header, baris kedua pemisah `| --- |`, sel dipisah `|`, baris baru dalam sel ditulis `<br>`. Baris kosong boleh ada (mis. tabel risiko yang belum diisi); aplikasi membuangnya.
4. Teks yang disamarkan tetap apa adanya (`[MASKED DATA]`); aplikasi menganggapnya sebagai isi.
5. `context` yang kosong boleh dikirim; aplikasi membuangnya. Daftar tidak boleh kosong seluruhnya.
6. **Nomor halaman tidak diminta** (keputusan 23 November 2026). Akibatnya bukti dari TOR tampil dengan judul bagiannya, tanpa tombol lompat ke halaman PDF.

### Yang dilakukan aplikasi terhadap TOR

| Langkah | Penjelasan |
|---|---|
| Memilih bagian | ROCAN memilih bagian TOR per butir lewat dropdown (mis. "Dasar Hukum"). Judul di TOR dicocokkan lewat daftar sinonim di `app/services/review/sections.py`: `"1. Dasar Hukum"`, `"Landasan Hukum"`, `"G. Timeline"` (= Kurun Waktu) dikenali. Nomor di depan judul diabaikan. |
| Tidak ada judul yang cocok | LLM Tim A menerima `-` untuk bagian itu (sama seperti data latihnya). LLM Tim B menerima seluruh TOR (dengan batas panjang). |
| Membuang duplikat | Bagian yang teksnya sudah termuat penuh di bagian terpilih lain dibuang. |
| Tabel | Tim A (LLM): markdown tanpa penanda `[table]`. Tim B: `Kolom: nilai; Kolom: nilai` per baris, dengan baris induk jadwal ikut sebagai `Kelompok`. |

> **Bahan belajar: judul yang berbeda-beda.** Satker menulis `Dasar Hukum`, `Landasan Hukum`, atau `1. Dasar Hukum`. Mencocokkan judul persis akan gagal di TOR yang sedikit berbeda, dan hasilnya menyesatkan (bagian dianggap tidak ada, lalu dinilai "tidak sesuai"). Karena itu ada daftar sinonim yang bisa diperpanjang tanpa mengubah kode lain, dan dropdown memakai nama umum.

---

## 4. Format RAB (`rab`) [Disepakati]

Objek dengan empat kunci:

| Kunci | Tipe | Keterangan |
|---|---|---|
| `parser_version` | `str` | Mis. `"1.21-ekstraksi"`. Aplikasi menerima mayor `1.` dan menolak yang lain. |
| `metadata` | `dict` | Kop dokumen (tabel di bawah). |
| `struktur` | `list` | Pohon: RO › komponen › kelompok › akun, dengan item pada simpul `akun`. |
| `peringatan` | `list[str]` | Hal yang tidak terurai dengan yakin. Kunci selalu ada, boleh kosong. |

Contoh lengkap: [`examples/team-a/rab.example.json`](examples/team-a/rab.example.json).

### `metadata` yang dibaca aplikasi

| Field | Dipakai untuk |
|---|---|
| `volume`, `satuan_ukur` | Identitas prompt LLM Tim A (`Volume Rincian Output: 4 Dokumen`). Bila kosong, cadangannya `volume_suboutput` pada simpul RO **[Terbuka: apakah itu volume RO?]**, lalu `(tidak ditemukan)`. |
| `tahun_anggaran`, `ro` / `ro_tabel`, `alokasi_dana`, `jumlah_total_tercantum` | Bukti RAB bagi LLM Tim B (mis. keselarasan biaya TOR dan RAB). |
| `kementerian`, `unit_eselon2_satker`, `kegiatan`, `kro`, `penanggung_jawab`, `field_tersamar` | Butir format RAB (Bagian III). Aplikasi tidak menilainya sendiri: itu hasil `format_check`. |

Field lain di `metadata` boleh ada dan diabaikan.

### Simpul pada `struktur`

| `tipe` | Field yang dipakai |
|---|---|
| `ro` | `kode`, `uraian`, `volume_suboutput`, `children` |
| `komponen` | `kode`, `uraian`, `children` |
| `kelompok` (dan simpul lain tanpa `kode`) | `uraian` atau `label`, `children` |
| `akun` | `kode`, `uraian`, `items` |

Item pada `akun`: `uraian`, `rincian_perhitungan`, `volume`, `satuan`, `harga_satuan`, `jumlah`, `rumus_uraian` (semua boleh `null`). Aplikasi meratakan pohon ini menjadi daftar item lengkap dengan akun, komponen, dan kelompoknya.

### Yang **tidak** dilakukan parser, jadi dilakukan aplikasi

Parser hanya membaca angka; ia tidak menjumlah atau memeriksa. Maka pemeriksaan hitungan (volume × harga = jumlah, jumlah akun = jumlah item, total = alokasi) ada di sisi aplikasi. `scripts/check_extraction.py` menjalankan pemeriksaan per item sebagai contoh.

> **Bahan belajar: pemisahan tugas.** Memisahkan "membaca" dari "menilai" membuat tiap bagian mudah diuji. Parser yang diam-diam memperbaiki angka akan menyembunyikan kesalahan Satker, padahal menemukan kesalahan itulah gunanya review.

### Celah yang diketahui [Terbuka]

- `metadata.volume` dan `ro` kadang tidak terbaca (peringatan parser: `Header 'Volume' tidak ditemukan`).
- Simpul `komponen` belum memuat jenis (utama atau pendukung), padahal dibutuhkan rasio biaya pendukung 30% (PRD OQ-10).
- Versi parser pada contoh (`1.19`) berbeda dari kode (`1.21`); aplikasi hanya memeriksa mayor.

---

## 5. Hasil Lapis A (`format_check`) [Disepakati]

Hasil butir yang diperiksa dengan aturan, bukan LLM. Butir yang dimaksud (kode checklist klien):

| Bagian | Butir | Cara |
|---|---|---|
| I (TOR) | I.A.1 sampai I.L.1, I.S.1, I.T.1 | aturan |
| III (RAB) | III.A.1 sampai III.L.1 | aturan |
| IV | IV.B.1 (BAS), IV.C.1 (SBM), IV.D.1 (biaya pendukung ≤ 30%) | lookup/aturan |

I.M sampai I.R **tidak** ada di sini: itu dinilai LLM Tim A langsung dari teks TOR.

**Penyusun:** aplikasi, dari pemeriksaan berbasis aturan Tim A (`checklist_tor.py`, `checklist_rab.py`) lewat
`app/services/ingestion_tor_rab/tima.py`. Status Tim A diterjemahkan: `LOLOS` = `Sesuai`, `TIDAK` = `Tidak Sesuai atau perlu revisi`,
`MANUAL` = `Terjadi Kesalahan pada proses` (Tim A tidak bisa memutuskan; alasannya ditampilkan). Butir IV.B-IV.D dibaca tahap
`reference_table_check` dari `format_check` yang sama.

```json
{
  "ruleset_version": "2026.11",
  "items": [
    {"item_code": "I.A.1", "status": "Sesuai", "alasan": "Kementerian Komunikasi dan Digital tercantum pada kop TOR."},
    {"item_code": "I.S.1", "status": "Tidak Sesuai atau perlu revisi", "alasan": "Tanda tangan penanggung jawab tidak terdeteksi.",
     "bukti": [{"dokumen": "TOR", "bagian": "Penanggung Jawab"}]}
  ],
  "peringatan": []
}
```

| Field | Aturan |
|---|---|
| `ruleset_version` | Wajib. Versi aturan yang dipakai; dicatat pada hasil review. |
| `items[].item_code` | Sama dengan `display_code` butir di checklist (`I.A.1`, bukan `I.A`). Tiap kode paling banyak sekali. |
| `items[].status` | Tepat salah satu: `Sesuai`, `Tidak Sesuai atau perlu revisi`, `Terjadi Kesalahan pada proses`. |
| `items[].alasan` | Teks yang aman ditampilkan ke ROCAN dan Satker. Teknis internal tidak ditulis di sini. Pada butir RAB, nominal ditulis dengan format Indonesia (`Rp27.989.000`, `48,26%`), begitu pula `saran`; pemeriksaan RAB Tim A menulisnya dengan format Inggris. |
| `items[].bukti` | Opsional: daftar `{dokumen: "TOR"\|"RAB", bagian?, kutipan?, halaman?}`. `halaman` diisi `tima.py` untuk baris anggaran RAB (kolom `halaman` pohon RAB). Halaman bukti TOR, dan bukti RAB tanpa `halaman` (identitas, penandatangan), dicari aplikasi dari `tor_halaman`/`rab_halaman`. |
| `items[].saran` | Opsional: perbaikan yang disarankan, teks. Diisi untuk butir `Tidak Sesuai atau perlu revisi`; tampil sebagai saran butir. |
| `items[].rincian` | Opsional, hanya IV.B-IV.D: tabel rincian Tim A untuk pop-up "Rincian", `{title, reference, tables: [{title, headers, rows, total_rows?}]}`. Isi sel berupa teks. Kolom teknis (`Lokasi`, `Kode alasan`) dibuang, dan kolom `Hasil` memakai `Sesuai` / `Tidak sesuai` / `Periksa manual`. Angka ditulis dengan format Indonesia (`8.190.000`, `1,54%`); angka tanpa pemisah (kode akun, nomor) tidak diubah. `reference` = dokumen acuan: BAS KEP-331/PB/2021 untuk IV.B, SBM sesuai tahun anggaran RAB untuk IV.C dan IV.D (`null` bila tahun tidak terbaca). IV.D punya dua tabel: rincian komponen pendukung dan perhitungannya. Paling banyak 2.000 baris per tabel; `total_rows` diisi bila terpotong. Bukan objek dengan daftar `tables` → hasil ekstraksi ditolak. |
| `peringatan` | Wajib ada, boleh kosong. |

**Aturan pemetaan di aplikasi:** butir checklist bawaan yang aktif tetapi tidak ada di `items` menjadi `Terjadi Kesalahan pada proses` ("Item tidak ada pada hasil Lapis A"). Kode di `items` yang tidak ada di checklist diabaikan dan dicatat. Bila `format_check` bernilai `None`, semua butir Lapis A menjadi `Terjadi Kesalahan pada proses` dan ROCAN dapat menjalankan ulang.

> **Bahan belajar: tiga status, bukan dua.** Menjawab "tidak sesuai" ketika sebenarnya pemeriksaan **gagal berjalan** (halaman tak terbaca) akan menuduh Satker atas kesalahan yang bukan miliknya. Status ketiga memisahkan "dokumen salah" dari "alat gagal", dan itulah yang membuat hasil bisa dipercaya.

---

## 6. Versi dan perubahan

| Versi | Perubahan |
|---|---|
| 1.0 | Skema awal (`schema_version`, `dokumen`, `halaman[]`, `blok[]`). **Digantikan**; tidak ada keluaran Tim A yang memakainya. |
| 2.0 | TOR berupa daftar `{section_title, context}`; RAB berupa pohon dengan `metadata`; Lapis A disederhanakan; `extraction_path` dan `warnings` pada pembungkus. |

Aturan perubahan: menambah field opsional tidak menaikkan versi. Mengubah arti, nama, atau menghapus field menaikkan mayor, dan Tim 2 harus diberi tahu sebelum dipakai di produksi. `parser_version` RAB naik setiap parser berubah; hanya mayornya yang diperiksa aplikasi.

---

## 7. Cara menguji sebelum serah terima

Dari folder `backend`:

```bash
python scripts/check_extraction.py \
  --tor hasil_tor.json --rab hasil_rab.json --format-check hasil_lapis_a.json
```

Skrip memakai kode pembaca yang sama dengan pipeline, lalu mencetak:

- bagian TOR yang terbaca, dan bagian mana yang ditemukan untuk setiap panggilan LLM Tim A (I.M sampai I.R) dan setiap pilihan dropdown;
- ringkasan RAB: jumlah item, volume RO beserta sumbernya, peringatan parser, dan hitungan item yang tidak cocok;
- ringkasan Lapis A per status.

Kode keluar 1 bila ada berkas yang tidak sah. Berkas contoh di `docs/api/examples/team-a/` lulus pemeriksaan ini dan diuji otomatis, jadi dokumen ini tidak bisa menyimpang diam-diam dari kode.

### Daftar periksa Tim A

- [ ] `extract()` mengembalikan semua kunci di §2, termasuk `warnings` walau kosong.
- [ ] Setiap record TOR punya `section_title` dan `context` berupa teks.
- [ ] Tabel TOR dibungkus `[table]` … `[/table]`.
- [ ] RAB memuat `parser_version`, `metadata`, `struktur`, `peringatan`.
- [ ] Butir Lapis A memakai `display_code` checklist, dan tidak ada yang dobel.
- [ ] Dokumen yang gagal bernilai `None` disertai `warnings`, bukan exception, kecuali keduanya gagal.
- [ ] Dependensi baru sudah ada di `backend/requirements.txt` (mis. `pdfplumber`; `pytesseract` memerlukan Tesseract di image Docker).

---

## 8. Pertanyaan terbuka

| # | Pertanyaan | Dampak |
|---|---|---|
| 1 | Apakah `volume_suboutput` sama dengan Volume RO, dan satuannya dari mana? | Identitas prompt butir I.M.3. |
| 2 | Bisakah simpul `komponen` memuat jenis (utama/pendukung)? | Rasio biaya pendukung (OQ-10). |
| 3 | ~~Siapa yang menyusun `format_check`?~~ Terjawab: aplikasi, dari pemeriksaan aturan Tim A (bagian 5). | - |
| 4 | ~~Signature lookup BAS/SBM?~~ Terjawab: `checklist_rab.py` Tim A menghitung IV.B-IV.D bersama Bagian III; hasilnya masuk `format_check`. | - |
| 5 | Apakah RAB dalam bentuk XLSX didukung? | Validasi unggahan. |
| 6 | Bagaimana jalur cadangan (Docling) memetakan keluarannya ke bentuk §3 dan §4? | PRD FR-EXT-07. |

---

## 9. Glosarium

| Istilah | Arti |
|---|---|
| Lapis A | Pemeriksaan format dan kelengkapan berbasis aturan (tanpa LLM). |
| Adapter | Kode di aplikasi yang membaca bentuk mentah Tim A dan menyajikannya ke bagian lain (`app/services/review/documents.py`). |
| Bagian (TOR) | Satu record `{section_title, context}`. |
| Butir | Satu baris checklist (`display_code`, mis. `I.M.2`). |
| Idempoten | Dipanggil berulang dengan masukan sama tidak mengubah apa pun selain hasilnya. |
| Jalur cadangan | Ekstraksi lewat Docling bila jalur utama gagal; urusan internal modul. |
