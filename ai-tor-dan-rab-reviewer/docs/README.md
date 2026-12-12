# Dokumentasi Sistem Review TOR dan RAB

Semua file di folder ini (kecuali `archive/`) adalah dokumen **aktif**. Bila ada pertentangan, urutan acuannya:

1. [`prd.md`](prd.md) — kebutuhan produk (landasan utama).
2. `.kiro/specs/tor-rab-review-system/` — `requirements.md`, `design.md`, `tasks.md`; diturunkan dari PRD dan menjadi peta implementasi.
3. [`api/contract.md`](api/contract.md) — kontrak API target.

| File | Isi | Kapan dipakai |
|---|---|---|
| [`prd.md`](prd.md) | Kebutuhan produk, keputusan (K-nn), pertanyaan terbuka (OQ-nn) | Menentukan *apa* yang dibangun |
| [`api/contract.md`](api/contract.md) | Kontrak API publik `/api/v1`, API service Tim 1, pemakaian Docling | Membangun backend/frontend dan integrasi Tim 1 |
| [`api/team-a-extraction.md`](api/team-a-extraction.md) | Kontrak `extract()` Tim A v2.0: format TOR, RAB, Lapis A, contoh, dan cara menguji | Tim A menyerahkan hasil ekstraksi; memahami batas modul Tim A dan aplikasi |
| [`api/runtime-status.md`](api/runtime-status.md) | Endpoint yang benar-benar ada di kode saat ini | Mengecek apa yang sudah bisa dipakai frontend |
| [`dev/e2e-tanpa-model.md`](dev/e2e-tanpa-model.md) | Uji end-to-end tanpa model: server LLM tiruan, `DEV_EXTRACTION_DIR`, compose override | Menjalankan pipeline penuh sebelum model Tim A/B siap |
| [`api/openapi-runtime.yaml`](api/openapi-runtime.yaml) | Snapshot OpenAPI lama (manual) | Referensi saja; sumber kebenaran runtime adalah `/api/openapi.json` |
| [`api/schemas/team1-extraction.schema.json`](api/schemas/team1-extraction.schema.json) | JSON Schema hasil ekstraksi Tim 1 (v1.0; **digantikan** `team-a-extraction.md`) | Validasi keluaran Tim 1 dan fallback Docling |
| [`api/schemas/team1-format-check.schema.json`](api/schemas/team1-format-check.schema.json) | JSON Schema hasil Lapis A (usulan lama; **digantikan** `team-a-extraction.md` §5) | Bahan kesepakatan dengan Tim 1 |
| [`archive/`](archive/README.md) | Dokumen lama yang sudah digantikan | Riwayat saja; **jangan** dijadikan acuan |

## Aturan pemeliharaan

- Perubahan keputusan produk dicatat dulu di `prd.md` (§19 Log Keputusan), lalu `.kiro` dan `api/contract.md` diselaraskan dengan izin pemilik produk.
- `api/runtime-status.md` diperbarui setiap kali satu grup endpoint dimigrasikan dan lulus tes.
- Dokumen yang digantikan dipindahkan ke `archive/` dengan header **SUPERSEDED**, bukan dihapus.
- Penamaan file: huruf kecil, kata dipisah tanda hubung, tanpa nomor versi di nama file (versi dicatat di dalam dokumen).
- Dokumen klien dan dataset tetap di `dokumen-pendukung/` (di luar Git).
