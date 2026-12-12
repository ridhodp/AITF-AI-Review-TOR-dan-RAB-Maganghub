# AITF Tim B (LLM Screening TOR): isi Drive

Diperbarui 2026-11-23. Root: https://drive.google.com/drive/folders/1clkTFk-y6PUbWni3XMCgRlCe41ZB3AYF

| Folder | Isi |
|---|---|
| `01-data/source` | Data sumber asli (TOR, Excel checklist). Hanya dibaca, jangan diubah. |
| `01-data/corpus` | `extracted_v2.zip`: teks 171 TOR asli hasil ekstraksi dan pemecahan bab, sudah dimasking. |
| `01-data/synthetic_v9` | TOR sintetis v9: `docs_v9.zip` (228 TOR), `manifest.jsonl` (rancangan kasus + label), `REPORT.md`. |
| `01-data/sft` | Bundle dataset ablation lama (v4, v5). |
| `01-data/sft_v84` | Dataset SFT format prompt v8.4. `jobs.jsonl` = input ke guru, `raw.jsonl` = jawaban guru (cc/claude-sonnet-5-5), `train/val/test.jsonl` = baris siap latih yang lolos gerbang, `stats.json` = ringkasan. Masih berjalan (per 23-11: 385 baris siap dari 41 TOR). |
| `02-notebooks` | Notebook Colab/Kaggle v2 s.d. v5; tiap versi = versi sebelumnya + cell baru. Riwayat di `CHANGELOG.md`. |
| `02-notebooks/hasil` | Notebook yang sudah dijalankan lengkap dengan output: v3 (JupyterHub), v4 ablation S1, v5 ablation S2, e2e-topk-local / out-corpus / out-topk (eksperimen 5-11). |
| `03-llm-progress` | `results/`: output dan skor ablation per versi; `models/`: catatan model. |
| `04-kontrak` | Format JSON backend <-> pipeline LLM (request, response, registry checklist) dan `prompt_v8.4.md`. Baca `README.md` di dalamnya. |
| `docs` | Dokumen 12-23: riwayat prompt, pipeline, spesifikasi dataset v9, format retrieval, kontrak output, jendela/call fleksibel, hasil ablation S1 dan S2. |
| `src` | Snapshot kode pipeline (zip, tanggal terbaru = versi terkini). |
| `_archive` | File lama, tidak dipakai lagi. |
| `LOG.md` | Catatan kronologis semua perubahan dan eksperimen. |

Kode lengkap: GitHub privat `AITF-Komdigi-x-UGM-Batch-2-2026/tim-B-sft`.
