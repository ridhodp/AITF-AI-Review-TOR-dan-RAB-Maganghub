# AITF – AI Review TOR dan RAB (Maganghub)

**Jeli**, asisten AI untuk me-review dokumen TOR (Terms of Reference) dan RAB (Rincian Anggaran Biaya). Setiap temuan disertai bukti halaman dan kutipan, dan keputusan akhir tetap di tangan reviewer.

Dikembangkan dalam program **AI Talent Factory (AITF) Batch 2, Komdigi x UGM** dan **Maganghub Batch 2 Biro Perencanaan**, 2026.

## Ringkasan

Jeli memeriksa kelengkapan format, kualitas substansi, kesesuaian TOR dan RAB, serta kepatuhan terhadap BAS dan SBM. Dokumen diekstrak dari PDF, DOCX, XLSX, dan hasil scan menjadi Markdown terstruktur. Kelengkapan format diperiksa dengan aturan PMK, sedangkan substansi dinilai dengan model bahasa yang mengambil rujukan dari dokumen acuan (RPJMN, Renstra, PMK) melalui pipeline RAG.

Alur *human-in-the-loop* menjaga jejak audit: hasil AI tidak bisa diubah, setiap koreksi reviewer tercatat, dan akses dibatasi per peran (Satker, ROCAN, Super Admin).

## Hasil uji awal

Uji terhadap 4 pasang TOR dan RAB (171 butir checklist) yang juga direview manual:

| Ukuran | Hasil |
|---|---|
| Butir yang sama dengan reviu manual | **87,7%** (150 dari 171) |
| Temuan manual yang ikut ditemukan Jeli | **85,7%** (18 dari 21) |
| Waktu proses rata-rata per pengajuan | ±31 detik |

Ujinya baru mencakup 4 dokumen, jadi angka ini masih indikatif.

## Teknologi

- **AI / RAG:** Docling, embedding multilingual E5, Qdrant (hybrid dense + BM25), vLLM (API kompatibel OpenAI), SFT (Qwen3)
- **Backend:** Python, FastAPI, Celery, Redis, PostgreSQL, Alembic
- **Frontend:** React, TypeScript, Vite
- **Infrastruktur:** Docker Compose, Caddy, GitHub Actions, VPS

## Isi repository

| Folder | Isi |
|---|---|
| [`ai-tor-dan-rab-reviewer`](ai-tor-dan-rab-reviewer) | Aplikasi utama Jeli: backend, frontend, landing page, dokumentasi, dan konfigurasi deploy |
| [`integrated_extractor-checklist-main`](integrated_extractor-checklist-main) | Ekstraktor TOR/RAB terintegrasi dengan checklist engine |
| [`tim-A-main`](tim-A-main) | Ekstraksi dokumen dan pemeriksaan kelengkapan format berbasis aturan PMK |
| [`tim-B-sft-main`](tim-B-sft-main) | Ingestion, retrieval, evaluator LLM, dan SFT |
| [`ingestion-data-acuan-main`](ingestion-data-acuan-main) | Pipeline ekstraksi dan pengindeksan dokumen acuan (versi lama) |
| [`sintesa-data-tim-A-main`](sintesa-data-tim-A-main) | Dataset sintetis TOR untuk pelatihan dan evaluasi model |

Bobot model `integrated_extractor-checklist-main/Model-Checklist-Engine/adapter_model.safetensors` (±132 MB) tidak disertakan karena ukurannya besar.

File `.env` tidak disertakan. Salin `.env.example` di tiap modul, lalu isi nilainya sendiri.

## Kredit

Proyek tim AITF Batch 2, Komdigi x UGM dan Maganghub Batch 2 Biro Perencanaan.
