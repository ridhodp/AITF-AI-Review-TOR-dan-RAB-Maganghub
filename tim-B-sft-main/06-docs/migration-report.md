# Laporan Migrasi Workspace AITF

Tanggal: 2026-10-23

## Hasil

Workspace dipindahkan ke alur:

```text
01-source-data → 02-ingestion → 03-retrieval → 04-llm → 05-backend → 06-docs
```

Tidak ada file sumber yang dihapus. Artefak nonaktif dipindahkan ke `archive/`.

## Integritas

- Manifest awal: 373 file; 474.963.121 byte, tidak termasuk `archive/`.
- Seluruh content hash file non-cache awal tetap tersedia.
- Empat file yang sengaja diperbarui memiliki salinan byte-exact awal di `archive/pre-migration-modified-files/`.
- Notebook lama yang semula ada dua kali tetap disimpan dua kali di archive.
- Satu hash lama tidak dipertahankan: `radish-pilot/tests/__pycache__/test_e2e_v2.cpython-314.pyc`. Python menulis ulang cache transient ini saat test; source `.py` terkait tetap tersedia dalam versi lama dan aktif.
- Bukti: `archive/manifests/before-migration.json`, `after-migration-full.json`, dan `preservation-check.json`.

## Verifikasi

- 20/20 test LLM lulus.
- 3/3 test manifest lulus.
- Notebook v2 dibangun menjadi 22 cells; seluruh code cell valid secara sintaksis.
- Seluruh JSON di `03-retrieval/` dan `04-llm/` valid.
- Referensi aktif lama (`radish-pilot`, `Kebutuhan Data UGM Batch 2`, `docs/llm-pipeline`, `backend/`) tidak tersisa pada dokumentasi aktif. Design/plan historis tetap menyebut source path sebagai riwayat migrasi.

## Batasan tetap

- Root bukan Git repository; tidak ada commit migrasi.
- Repository `ingestion-data-acuan` tetap canonical untuk tahap 02.
- Top-K API, pipeline TOR, PostgreSQL integration, version registry, mapping final, dan arti `C04-Q3` masih membutuhkan kerja/keputusan lintas tim.
