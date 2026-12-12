# 6 Dokumen TOR+RAB "Tidak Lolos Reviu Analisis"

Dataset sintetis untuk ML: setiap file **formatnya identik** dengan template
(`template/Dummy_TOR_RAB_2026.docx`) tetapi isinya sengaja melanggar butir-butir
tertentu pada `Checklist Reviu Analisis`. Setiap file memakai **jenis revisi yang
berbeda antar bagian** — tidak ada dua file dengan pola pelanggaran yang sama.

Aturan bisnis (sesuai checklist): **jika salah satu butir tidak terpenuhi, seluruh
dokumen dinyatakan REVISI / TIDAK LOLOS.**

## Ringkasan

| File | Judul | Pelanggaran | Jumlah | Tanda tangan |
|---|---|---|---|---|
| `R1_Dummy_TOR_RAB_Revisi_2026.docx` | Kekosongan Identitas TOR | I.A, I.B, I.C, I.D, I.E, I.H, I.K, I.L, I.T | 9 | normal / roll |
| `R2_Dummy_TOR_RAB_Revisi_2026.docx` | Kerangka Logika Program Lemah | III.A, III.B.1–4, III.C.1, II.D.2 | 7 | lean / normal |
| `R3_Dummy_TOR_RAB_Revisi_2026.docx` | RAB Tidak Lengkap & Tidak Sinkron | IV.D, IV.E, IV.F, IV.H, IV.I, IV.J, V.A | 7 | two-line / light |
| `R4_Dummy_TOR_RAB_Revisi_2026.docx` | Risiko Tanpa Mitigasi & Harga di Atas SBM | III.C.2, V.C | 2 | roll / underline |
| `R5_Dummy_TOR_RAB_Revisi_2026.docx` | Tanpa Tanda Tangan & NIP | I.S, I.T, IV.K, IV.L | 4 | **tanpa ttd** |
| `R6_Dummy_TOR_RAB_Revisi_2026.docx` | Kodefikasi BAS Salah & Dasar Hukum Tidak Relevan | V.B, I.M.2, III.C.2 | 3 | underline / lean |

Semua dokumen: Kementerian Komunikasi dan Digital (kecuali baris K/L yang dihapus
pada R1), Unit Eselon II Direktorat Pemberdayaan Informatika / Direktorat Tata Kelola
Aplikasi Informatika, TA 2026.

## Rincian Pelanggaran per File

### R1 — Kekosongan Identitas TOR (Bagian I, kelengkapan)
Tabel identitas TOR sengaja tidak lengkap dan blok tanda tangan tanpa NIP.

| Kode | Butir checklist | Bentuk pelanggaran |
|---|---|---|
| I.A | Informasi Kementerian/Lembaga | baris K/L dihapus dari tabel identitas |
| I.B | Informasi Unit Eselon I/II | baris dihapus |
| I.C | Informasi Program | baris dihapus |
| I.D | Informasi Sasaran Program | baris dihapus |
| I.E | Indikator Kinerja Program | baris dihapus |
| I.H | Indikator Kinerja Kegiatan | baris dihapus |
| I.K | Volume Rincian Output | baris dihapus |
| I.L | Satuan Rincian Output | baris dihapus |
| I.T | NIP penanggung jawab | NIP tidak dicantumkan |

Bagian RAB dibiarkan lengkap → revisi murni di sisi TOR (Bagian I).

### R2 — Kerangka Logika Program Lemah (Bagian III, kualitas program)
Narasi sengaja dibuat minimal sehingga tidak ada kerangka logis yang bisa ditelusuri.

| Kode | Butir checklist | Bentuk pelanggaran |
|---|---|---|
| III.A | Selaras PN/RPJMN/RKP/PKPN/Renstra/Direktif | tidak ada satu pun rujukan kebijakan |
| III.B.1 | Output ↔ Sasaran Kegiatan | tidak ada pernyataan keterkaitan |
| III.B.2 | Sasaran Kegiatan ↔ indikator/target RKP | tidak ada rujukan RKP |
| III.B.3 | Keterkaitan Komponen → Rincian Output | tidak dijelaskan |
| III.B.4 | Prinsip SMART | sasaran/indikator memakai kata kerja aktif ("Membangun", "Meningkatkan"), bukan kata kerja pasif terukur |
| III.C.1 | Rincian Output dalam 5W+1H | gambaran umum 105 karakter, tanpa unsur lokasi/volume/waktu/pelaksana |
| II.D.2 | Klaim Prioritas Nasional | mengklaim mendukung Prioritas Nasional tanpa pembuktian RKP |

### R3 — RAB Tidak Lengkap & Tidak Sinkron (Bagian IV + V)
Tabel identitas RAB terpotong dan total anggaran berbeda dari TOR.

| Kode | Butir checklist | Bentuk pelanggaran |
|---|---|---|
| IV.D | Sasaran Kegiatan di RAB | baris dihapus |
| IV.E | Indikator Kinerja Kegiatan di RAB | baris dihapus |
| IV.F | Klasifikasi Rincian Output di RAB | baris dihapus |
| IV.H | Volume di RAB | baris dihapus |
| IV.I | Satuan Ukur di RAB | baris dihapus |
| IV.J | Alokasi Dana di RAB | baris dihapus |
| V.A | RAB menjelaskan kebutuhan anggaran TOR | TOR Rp1.571.000.000 vs RAB Rp1.721.000.000 (selisih Rp150 juta) |

Catatan: TOR lengkap dan benar; revisi murni di sisi RAB + sinkronisasi.

### R4 — Risiko Tanpa Mitigasi & Harga di Atas SBM (Bagian III.C + V.C)
Dua pelanggaran substantif yang tidak berkaitan satu sama lain.

| Kode | Butir checklist | Bentuk pelanggaran |
|---|---|---|
| III.C.2 | Manajemen risiko (identifikasi kejadian/kondisi/faktor) | tabel risiko hanya berkolom No, Risiko, Kemungkinan, Dampak — kolom **Strategi Mitigasi** dihapus |
| V.C | Harga satuan ≤ SBM | 4 butir harga satuan jauh di atas SBM (tertinggi Rp2.500.000.000) |

### R5 — Tanpa Tanda Tangan & NIP (kelengkapan, lintas bagian)
Pelanggaran konsisten di TOR **dan** RAB.

| Kode | Butir checklist | Bentuk pelanggaran |
|---|---|---|
| I.S | Penanggung jawab TOR + tanda tangan | blok ttd ada, gambar tanda tangan **tidak disisipkan** |
| I.T | NIP di TOR | NIP tidak dicantumkan |
| IV.K | Penanggung jawab RAB + tanda tangan | gambar tanda tangan tidak disisipkan |
| IV.L | NIP di RAB | NIP tidak dicantumkan |

Satu-satunya file tanpa gambar tanda tangan sama sekali (`<w:drawing>` = 0).

### R6 — Kodefikasi BAS Salah, Dasar Hukum Tidak Relevan, Risiko Dangkal
Tiga jenis pelanggaran berbeda di tiga bagian berbeda.

| Kode | Butir checklist | Bentuk pelanggaran |
|---|---|---|
| V.B | Kodefikasi sesuai Bagan Akun Standar | 4 kode akun palsu (666666, 777777, 888888, 999999) di luar BAS |
| I.M.2 | Dasar hukum terkait langsung dengan Rincian Output | 2 butir dasar hukum tidak relevan (Permen Pertanian & Permen Pendidikan Tinggi untuk RO digital) |
| III.C.2 | Manajemen risiko | risiko hanya berupa kata/frasa tunggal ("Anggaran", "Cuaca"), tanpa penyebab maupun mitigasi |

## Variasi yang Dijaga

- **Jenis pelanggaran berbeda tiap file**: kelengkapan identitas (R1), kualitas
  kerangka logis (R2), kelengkapan+sinkronisasi RAB (R3), substantif risiko+SBM (R4),
  tanda tangan/NIP lintas bagian (R5), kodefikasi+dasar hukum (R6).
- **Lokasi pelanggaran berbeda**: hanya TOR (R1), hanya RAB (R3), TOR+RAB (R5),
  campuran (R2, R4, R6).
- **Tingkat keparahan berbeda**: 2 butir (R4) sampai 9 butir (R1).
- **Tanda tangan tetap bervariasi** pada 5 file (7 gaya × 3 warna tinta), dan
  R5 sengaja tanpa ttd sebagai pelanggaran I.S/IV.K.

## Verifikasi

`tools/verify_revisi.py` memeriksa ulang setiap dokumen terhadap setiap butir yang
diniatkan, dan memastikan atribut format (font, margin, border tabel, shading)
tetap identik dengan template:

```
RESULT: SEMUA PELANGGARAN TERBUKTI
```

Perintah:
```bash
/tmp/dx/.venv/bin/python make_specs_revisi.py                 # 6 spec JSON
/tmp/dx/.venv/bin/python gen_from_specs.py specs_revisi output_revisi
/tmp/dx/.venv/bin/python tools/verify_revisi.py               # bukti pelanggaran
```
