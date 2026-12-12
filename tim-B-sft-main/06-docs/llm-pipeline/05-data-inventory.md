# Inventaris Data AITF untuk LLM

## Dokumen objek

| Jenis | Lokasi lokal | Peran |
|---|---|---|
| TOR pilot | `01-source-data/tor/masked/HASILv4MASK.pdf` | Objek penilaian substansi |
| TOR masked | `01-source-data/tor/masked/1 Oktober 2025/` | Kandidat perluasan corpus |
| TOR asli | `01-source-data/tor/original/` | Sampel non-masked |
| RAB pilot | `01-source-data/rab/masked/059.WA.4485.EBD.955 RAB Manajemen Keuangan.pdf` | Objek anggaran pilot |
| RAB masked | `01-source-data/rab/masked/` | Kandidat data terstruktur |

## Checklist

| Data | Lokasi | Peran |
|---|---|---|
| Checklist Reviu Analisis | `01-source-data/checklist/Checklist Reviu Analisis (1).xlsx` | Sumber criterion, question, rubric, recommendation |

## Dokumen acuan — arahan biro perencanaan terbaru

| Kelompok | Ekstraksi | Catatan |
|---|---|---|
| RPJMN / Perpres 12/2025 | Tidak | Jangan masuk corpus baru |
| Renstra / Permenkomdigi 16/2025 | Ya, hanya Excel | Gunakan matriks kinerja/pendanaan |
| RKP / Perpres 117/2025 | Tidak | Jangan masuk corpus baru |
| SBM dan BAS | Ya | Untuk rule/lookup; tidak seluruhnya cocok untuk prompt LLM |
| Kepmen | Ya, highlight biru | Scope ekstraksi perlu marker eksplisit |
| PMK 41 | Ya, versi summary | Gunakan summary resmi yang disediakan |
| Perpres | Ya, daftar direktif Presiden | Corpus untuk query direktif |
| PKPN | Ya, delapan klaster program | Corpus ringkas prioritas |
| PN | Ya, hanya halaman 1 | Corpus ringkas prioritas nasional |

Sumber arahan: folder Drive `2. Dokumen pendukung (kepmen, dll)` yang diperbarui 20–21 Oktober 2026.

## Artifact teknis

| Artifact | Lokasi |
|---|---|
| Pilot LLM | `04-llm/` |
| Notebook v2 | `04-llm/notebooks/AITF_End_to_End_Kaggle_v2.ipynb` |
| Backend prototype | `05-backend/implementation/` |
| Reference ingestion | Repository private `ingestion-data-acuan` |

## Aturan pengelolaan

1. File asli tidak disalin ke folder dokumentasi.
2. Setiap document harus memiliki `document_id`, checksum, category, dan version.
3. Corpus produksi hanya memuat subset yang disetujui biro perencanaan.
4. SBM/BAS numerik diprioritaskan sebagai tabel/rule lookup, bukan passage LLM.
5. Ground truth disimpan terpisah dari payload produksi.
