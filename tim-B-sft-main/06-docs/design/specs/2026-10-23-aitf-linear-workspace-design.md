# AITF Linear Workspace Design

## Tujuan

Merapikan workspace lokal AITF menjadi alur linear yang membedakan kepemilikan Tim Extraction/Chunking dan Tim Radish, tanpa menghapus dokumen atau hasil kerja lama.

## Struktur target

```text
aitf/
├── README.md
├── 01-source-data/
│   ├── checklist/
│   ├── tor/
│   ├── rab/
│   ├── reference/
│   └── templates/
├── 02-ingestion/
│   ├── README.md
│   ├── github-reference.md
│   └── extraction-output/
├── 03-retrieval/
│   ├── README.md
│   ├── queries/
│   ├── examples/
│   └── ground-truth/
├── 04-llm/
│   ├── README.md
│   ├── contracts/
│   ├── src/
│   ├── notebooks/
│   ├── tests/
│   └── outputs/
├── 05-backend/
├── 06-docs/
└── archive/
    ├── old-notebooks/
    ├── old-outputs/
    ├── screenshots/
    └── miscellaneous/
```

## Kepemilikan

### Tim Extraction/Chunking: 01–03

- `01-source-data`: dokumen AITF yang menjadi input ingestion.
- `02-ingestion`: mengikuti repository private `ingestion-data-acuan`; flow PDF → Docling hierarchical chunk → JSONL/metadata → multilingual E5 → Qdrant `reference_documents`.
- `03-retrieval`: query, ground truth, contoh response Top-K TOR/acuan, dan kontrak handoff menuju LLM.

Repository GitHub tetap canonical untuk kode Tim Extraction/Chunking. Workspace lokal menyimpan data sumber, dokumentasi integrasi, contoh payload, dan output yang diperlukan—bukan fork kode tanpa kebutuhan.

### Tim Radish: 04–06

- `04-llm`: input/output contract, prompt/evaluator/verifier, notebook aktif, test, dan output eksperimen.
- `05-backend`: prototype backend dan kontrak API/database yang relevan dengan LLM.
- `06-docs`: workflow, inventaris data, pembagian tanggung jawab, serta keputusan terbuka.

## Aturan migrasi

1. Tidak ada file yang dihapus.
2. Dokumen asli dipindahkan ke `01-source-data` dengan kategori yang jelas.
3. `radish-pilot` dipecah: kode aktif ke `04-llm`; notebook/output lama ke `archive`.
4. `backend` dipindahkan ke `05-backend` tanpa mengubah isinya.
5. Dokumen kontrak yang sudah dibuat dipindahkan ke `04-llm/contracts` atau `06-docs` sesuai fungsi.
6. File umum seperti NDA, screenshot, portofolio, dan notebook tanpa status jelas masuk `archive`, bukan dihapus.
7. Semua link dokumentasi lokal diperbarui setelah perpindahan.
8. File besar dan data sensitif tetap di luar Git kecuali repository memiliki kebijakan eksplisit.

## Pemetaan sumber saat ini

| Sumber saat ini | Target |
|---|---|
| `Kebutuhan Data UGM Batch 2/1. Checklist review` | `01-source-data/checklist` |
| `Kebutuhan Data UGM Batch 2/3. Template TOR dan RAB` | `01-source-data/templates` |
| TOR masked/asli | `01-source-data/tor` |
| RAB masked | `01-source-data/rab` |
| Dokumen pendukung | `01-source-data/reference` |
| `docs/llm-pipeline/catalogs/query-substansi.json` | `03-retrieval/queries` |
| Ground truth tim chunking | `03-retrieval/ground-truth` bila tersedia lokal |
| `radish-pilot/src`, core, builder | `04-llm/src` |
| Notebook aktif v2 | `04-llm/notebooks` |
| Unit test v2 | `04-llm/tests` |
| Output Kaggle | `04-llm/outputs` atau archive berdasarkan status |
| Kontrak LLM | `04-llm/contracts` |
| `backend` | `05-backend` |
| Dokumentasi lintas-tim | `06-docs` |

## Verifikasi

- Seluruh file awal masih ada tepat satu kali setelah migrasi.
- Tidak ada file terhapus.
- JSON contract tetap valid.
- Test Tim Radish tetap dapat dijalankan dari lokasi baru.
- Notebook aktif dapat ditemukan dari `04-llm/README.md`.
- Dokumentasi menyebut jelas status `implemented`, `proposed`, dan `needs agreement`.

## Risiko

- Import Python dan path notebook dapat rusak setelah perpindahan; harus diperbarui dan diuji.
- File besar membuat operasi lambat; perpindahan dilakukan dalam filesystem yang sama.
- Root workspace bukan Git repository; migrasi tidak dapat dicatat sebagai satu commit kecuali repository baru dibuat.
