# AITF Screening Review & Audit Portal (Demo E2E)

Portal reviu dan audit interaktif untuk evaluasi end-to-end Screening 1 (Substansi & RAB) dan Screening 2 (Kategori Rincian Output) pada 66 bundle dokumen kementerian.

## Fitur Utama

1. **Selector 66 Bundle**:
   - Filter cepat: Semua (66), Satker Asli (29), Sintetis Cacat / Synthetic Defect Gold (37).
   - Indikator kelengkapan dokumen: TOR utuh, TOR + RAB, tag jenis cacat yang disuntikkan.

2. **Screening 1 (Substansi & RAB)**:
   - Evaluasi kriteria per RO (`GEN-II.A.1`, `GEN-II.B.1`, `GEN-II.B.2`, `GEN-IV.A.1`, `GEN-IV.B.1`, `GEN-IV.C.1`).
   - Kartu analisis, status (`PASS` / `NOT_PASS`), confidence score, alasan, dan rekomendasi perbaikan konkret.
   - Hasil cek aplikasi deterministik (`ARITHMETIC`, `SBM_CAP`, `BAS_CODE`).

3. **Screening 2 (Kategori RO)**:
   - Visualisasi waterfall berurutan: K1 &rarr; K2 &rarr; K3 &rarr; K4 (fallback).
   - Perbandingan rekomendasi sistem vs klaim Satker (`Sesuai`, `Tidak Sesuai atau perlu revisi`, `Klaim belum ada`).
   - Berhenti saat kriteria pertama `MATCH` atau memerlukan reviu manual jika `INSUFFICIENT_EVIDENCE`.

4. **Inspektor Evidence & Kutipan (Grounded Citations)**:
   - Seluruh kutipan hasil evaluasi model dapat diklik.
   - Saat diklik, sistem membuka dokumen sumber (TOR per bab atau RAB per blok akun) dan menyorot teks kutipan persis (*amber highlight*).

5. **Matriks Konsensus Guru (Gemini 3.8 vs 2.5)**:
   - Perbandingan prediksi multi-teacher secara berdampingan.
   - Evaluasi kesepakatan antar-keluarga model dan penentuan label konsensus per kriteria.

6. **ROCAN JSON Payload**:
   - Tampilan payload JSON envelope (`aitf.review-envelope.v1`) siap pakai untuk backend ROCAN (`candidate_only=True`, `human_review_required=True`).

## Menjalankan Server Demo

Server dibuat tanpa dependensi pihak ketiga (menggunakan Python Standard Library `http.server`):

```bash
python3 /Users/rpurusa/Downloads/aitf/04-llm/demo/server.py --port 8765
```

Buka peramban di: `http://localhost:8765/`
