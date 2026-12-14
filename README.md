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

## Menjalankan Jeli (dengan AI)

Butuh [Docker Desktop](https://www.docker.com/products/docker-desktop/) (Docker Compose 2.24 atau lebih baru). Pengaturan AI sudah terisi di `.env.example`: model berjalan di server AITF dan bisa dipakai tanpa API key. Skrip `siapkan-env` membuat `.env` dari file itu dan mengisi kata sandi database, Redis, dan `JWT_SECRET` dengan teks acak.

Windows (PowerShell):

```powershell
cd ai-tor-dan-rab-reviewer
powershell -ExecutionPolicy Bypass -File .\siapkan-env.ps1
docker compose up --build -d
```

Linux / macOS:

```sh
cd ai-tor-dan-rab-reviewer
sh siapkan-env.sh
docker compose up --build -d
```

Build pertama cukup lama karena image backend memuat PyTorch dan Docling. Setelah `docker compose ps` menunjukkan `api`, `frontend`, `postgres`, dan `redis` berstatus healthy, isi data awal:

```powershell
powershell -ExecutionPolicy Bypass -File .\siapkan-data.ps1     # Linux / macOS: sh siapkan-data.sh
```

Skrip ini membuat tiga akun dengan password acak (`superadmin`, `rocan1`, dan `satker1` di unit contoh 01/12), 3 Master RO contoh, checklist bawaan (39 pemeriksaan + 4 butir AI), dan isi kategori RO K1–K4. Password ditampilkan sekali dan disimpan di `akun-awal.txt` (tidak ikut ke Git). Skrip aman dijalankan ulang: data yang sudah ada dilewati.

Login di http://localhost:5173/masuk. Jeli siap dipakai: Satker mengajukan TOR dan RAB, AI mereview, ROCAN memverifikasi. Data yang diisi hanya data contoh; tidak ada dokumen TOR/RAB atau data pribadi di repo.

| Pengaturan AI | Model | Server |
|---|---|---|
| Tim A (isi TOR, perapian RAB) | `qwen3-8b` | `nugs3belas.aitalent.web.id` |
| Tim B (substansi TOR) / kategori RO | `allscreen7des` / `tor-screen2` | `nugs3belas.aitalent.web.id` |
| VLM (gambar di TOR) | `Qwen3VL` | `nugspuluh10.aitalent.web.id` |
| Embedding (dokumen acuan) | `qwen3-embedding` | `emp4tblznugs.aitalent.web.id` |

Untuk mengunggah dokumen acuan, isi `DOCLING_API_KEY` di `.env` dengan kunci dari admin Doclingo (BTD UGM). Setelah mengubah `.env`, jalankan `docker compose up -d api celery_worker` (`restart` tidak membaca ulang `.env`). Panduan deploy ke VPS ada di [`ai-tor-dan-rab-reviewer/docs/deploy.md`](ai-tor-dan-rab-reviewer/docs/deploy.md).

## Isi repository

Repository ini hanya berisi aplikasi Jeli di folder [`ai-tor-dan-rab-reviewer`](ai-tor-dan-rab-reviewer): backend, frontend, landing page, dokumentasi, dan konfigurasi deploy. Modul ekstraksi dan checklist Tim A (TIMA) sudah tercakup di `backend/third_party/tima`, dan penilaian AI memakai server model AITF, jadi tidak ada folder lain yang dibutuhkan. Detail aplikasi ada di [`ai-tor-dan-rab-reviewer/README.md`](ai-tor-dan-rab-reviewer/README.md), panduan deploy di [`docs/deploy.md`](ai-tor-dan-rab-reviewer/docs/deploy.md).

File `.env` tidak disertakan karena berisi kata sandi; buat dengan `siapkan-env` seperti langkah di atas.

## Kredit

Proyek tim AITF Batch 2, Komdigi x UGM dan Maganghub Batch 2 Biro Perencanaan.
