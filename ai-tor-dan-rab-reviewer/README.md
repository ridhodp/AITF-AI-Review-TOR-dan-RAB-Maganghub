<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="landing/public/logo-wordmark-light.svg">
    <img src="landing/public/logo-wordmark.svg" alt="Jeli" height="72">
  </picture>
</h1>

<p align="center"><strong>Asisten AI untuk review TOR dan RAB.<br>Setiap temuan ada buktinya. Keputusan tetap di tangan manusia.</strong></p>

<p align="center"><a href="#apa-yang-bisa-dilakukan-jeli">Fitur</a> · <a href="#cara-kerja">Cara kerja</a> · <a href="#hasil-uji-awal">Hasil uji</a> · <a href="#dikendalikan-manusia">Kendali manusia</a> · <a href="#dokumentasi">Dokumentasi</a> · <a href="#jalankan-dari-source">Jalankan</a> · <a href="landing/README.md">Landing page</a></p>

<p align="center"><img src="landing/public/jeli-poster.webp" alt="Jeli, maskot berbulu berwarna biru muda dengan tanduk dan tangan kuning" width="260"></p>

**Jeli** membantu ROCAN dan Satuan Kerja (Satker) memeriksa dokumen **TOR** (Terms of Reference) dan **RAB** (Rincian Anggaran Biaya). Jeli memeriksa kelengkapan format, kualitas substansi, kesesuaian TOR dan RAB, serta kepatuhan terhadap BAS dan SBM, lalu menunjukkan halaman dan kutipan yang menjadi dasar setiap temuan.

Hasil AI selalu berupa rekomendasi. ROCAN memverifikasi, mengoreksi bila perlu, dan memfinalisasi.

Dikembangkan oleh **Komdigi x UGM (AITF Batch 2)**.

> Status: dalam pengembangan dan uji. Alur utama (unggah, review otomatis, verifikasi, finalisasi) sudah berjalan, tetapi belum semua bagian siap produksi. Lihat [status runtime](docs/api/runtime-status.md) dan [hasil uji awal](#hasil-uji-awal).

## Untuk siapa

| Peran | Yang dilakukan di Jeli |
|---|---|
| **Satker** | Memilih RO dari Master RO, mengunggah TOR dan RAB (PDF), membaca hasil review, dan mengunggah ulang versi perbaikan. |
| **ROCAN** | Memverifikasi hasil AI butir demi butir dengan bukti di sampingnya, memfinalisasi, dan mengelola checklist, kategori RO, dokumen acuan, Master RO, dan akun. |
| **Super Admin** | Mengelola akun pengguna. |

## Apa yang bisa dilakukan Jeli

| Pekerjaan pemeriksaan | Bantuan Jeli |
|---|---|
| **Kelengkapan format** | Memeriksa butir TOR dan RAB (kementerian, unit, program, kegiatan, RO, volume, biaya, penanggung jawab, dan lainnya) dengan aturan yang pasti. |
| **Kualitas substansi** | Menilai latar belakang, strategi pencapaian keluaran, kerangka 5W+1H, dan keselarasan dengan dokumen acuan (RPJMN, Renstra, PMK, dan lainnya) memakai model bahasa. |
| **Kesesuaian TOR dan RAB** | Membandingkan komponen kegiatan di TOR dengan rincian di RAB. |
| **BAS dan SBM** | Mencocokkan kode akun dan harga satuan dengan tabel acuan, serta memeriksa batas biaya pendukung. |
| **Kategori RO** | Merekomendasikan kategori K1 sampai K4 beserta alasannya, untuk dibandingkan dengan klaim Satker. |
| **Bukti** | Menyertakan halaman dan kutipan TOR atau RAB pada setiap temuan. |
| **Kelola checklist** | ROCAN menambah, mengubah, dan menonaktifkan butir checklist, kategori, dan dokumen acuan tanpa mengubah kode. |

## Cara kerja

1. **Satker mengunggah.** Pilih RO dan unggah TOR dan RAB dalam bentuk PDF.
2. **Jeli memeriksa.** Review berjalan otomatis di latar belakang dalam beberapa tahap:

   ```text
   ekstraksi dokumen -> pemeriksaan format -> pemetaan bagian -> tabel acuan (BAS/SBM)
        -> pencarian dokumen acuan (RAG) -> penilaian substansi (Tim A, Tim B)
        -> kategorisasi RO -> penggabungan hasil
   ```

   Penilaian substansi dan kategorisasi berjalan bersamaan. Kegagalan satu butir tidak menggagalkan butir lain.
3. **ROCAN memverifikasi.** Hasil tampil per butir lengkap dengan bukti. ROCAN menyetujui atau mengoreksi, dan koreksi wajib disertai catatan.
4. **Hasil final.** Satker membaca hasil final. Hasil AI yang asli tetap tersimpan sebagai jejak audit.

## Coba review pertamamu

Syarat: aplikasi sudah berjalan (lihat [Jalankan dari source](#jalankan-dari-source)) dan model bahasa Tim A dan Tim B sudah terhubung.

1. **Masuk sebagai Satker.** Buka halaman utama, pilih **Masuk**, lalu gunakan akun Satker.
2. **Buat pengajuan.** Buka **Pengajuan baru**, pilih tahun anggaran dan RO, tulis judul, lalu unggah satu pasang TOR dan RAB (PDF).
3. **Ikuti progres.** Status berubah dari `menunggu_review` ke `dalam_proses` lalu `siap_diverifikasi`. Satu pasang dokumen biasanya selesai dalam hitungan detik sampai satu-dua menit.
4. **Masuk sebagai ROCAN.** Buka pengajuan tersebut, periksa butir yang ditandai **Perlu revisi**, lihat kutipan dan halamannya, lalu koreksi bila perlu.
5. **Finalisasi.** Pilih keputusan dan kategori final. Satker lalu melihat hasil final, dan bila perlu mengunggah versi perbaikan.

## Hasil uji awal

Empat pasang TOR dan RAB direview oleh Jeli dan oleh reviewer manusia (ROCAN), lalu 171 butir checklist dibandingkan satu per satu. Uji dilakukan pada versi `main` c7bad74, di server VPS.

| Ukuran | Hasil |
|---|---|
| Butir yang sama dengan reviu manual | **87,7%** (150 dari 171) |
| Temuan manual yang ikut ditemukan Jeli | **85,7%** (18 dari 21) |
| Butir yang ditandai Jeli dan juga ditandai manusia | 50,0% (18 dari 36) |
| Kategori RO yang sama | 3 dari 4 dokumen |
| Waktu proses rata-rata per pengajuan | sekitar 31 detik (17 sampai 55) |

Menurut metode: aturan pasti 94%, pencarian tabel 88%, model bahasa 80%, dan model bahasa dengan dokumen acuan 55%.

**Cara membacanya.** Jeli cenderung lebih ketat daripada reviewer: ia jarang melewatkan temuan, tetapi sebagian butir yang ia tandai dinilai sesuai oleh manusia. Karena itu setiap temuan tetap diverifikasi ROCAN. Ujinya baru mencakup 4 dokumen dan 4 reviewer, dan tiap reviewer menilai dokumen berbeda, jadi angka ini bersifat indikatif. Reviu manusia juga dianggap acuan padahal bisa keliru.

## Dikendalikan manusia

Jeli dirancang agar setiap keputusan bisa dipertanggungjawabkan.

<details>
<summary>Bagaimana hasil AI, verifikasi, dan jejak audit bekerja</summary>

- **Rekomendasi, bukan putusan.** Hasil AI berstatus belum diverifikasi sampai ROCAN memfinalisasi. Satker melihat hasil AI dengan penanda tersebut, dan keputusan serta kategori final hanya dari ROCAN.
- **Hasil asli tidak bisa diubah.** `Hasil_AI` disimpan terpisah dari `Hasil_Final` yang diedit ROCAN.
- **Setiap koreksi tercatat.** Penilaian ROCAN yang berbeda dari AI wajib disertai catatan, dan riwayat perubahan tersimpan.
- **Peran dibatasi.** Satker hanya melihat pengajuannya sendiri. Pengelolaan checklist, kategori, dokumen acuan, dan Master RO hanya untuk ROCAN.
- **Gagal secara terbuka.** Butir yang gagal dinilai AI ditandai **Terjadi Kesalahan pada proses** dengan alasannya, dan tidak diam-diam dianggap sesuai. Finalisasi diblokir sampai ROCAN menilainya sendiri.

Spesifikasi lengkapnya ada di [`docs/prd.md`](docs/prd.md).

</details>

## Bawa model sendiri

Jeli memanggil model bahasa lewat antarmuka kompatibel OpenAI, jadi model bisa dipasang di infrastruktur sendiri (misalnya vLLM atau Ollama). Ada dua tim model:

| Tim | Tugas | Variabel lingkungan |
|---|---|---|
| **Tim A** | Butir TOR bagian latar belakang sampai manajemen risiko | `LLM_TEAM_A_BASE_URL`, `LLM_TEAM_A_API_KEY`, `LLM_TEAM_A_MODEL` |
| **Tim B** | Substansi dengan dokumen acuan, butir buatan ROCAN, dan kategorisasi RO | `LLM_TEAM_B_BASE_URL`, `LLM_TEAM_B_API_KEY`, `LLM_TEAM_B_MODEL`, `LLM_TEAM_B_CATEGORY_MODEL` |

Panggilan ke model dijalankan paralel (batas `LLM_MAX_PARALLEL`, bawaan 4), sehingga server model dengan continuous batching seperti vLLM dapat melayani banyak permintaan sekaligus. Atur `LLM_MAX_PARALLEL=1` untuk menjalankan semuanya berurutan.

## Privasi dan keamanan

- Dokumen TOR dan RAB, hasil ekstraksi, dan database tidak disimpan di repository.
- Akses dipisahkan per peran. Redis, Qdrant, dan PostgreSQL hanya bisa dihubungi dari jaringan internal Docker.
- Landing page adalah situs statis tanpa pelacak, dengan Content Security Policy yang ketat (lihat [Landing page](landing/README.md)).
- Rahasia (`.env`, kunci API) tidak boleh masuk ke Git. Lihat [Keamanan sebelum push](#keamanan-sebelum-push).

## Dokumentasi

| Mulai dari sini | Isinya |
|---|---|
| [`docs/README.md`](docs/README.md) | Indeks dokumentasi. |
| [`docs/prd.md`](docs/prd.md) | Persyaratan produk (acuan utama). |
| [`docs/api/contract.md`](docs/api/contract.md) | Kontrak API. |
| [`docs/api/runtime-status.md`](docs/api/runtime-status.md) | Status runtime: apa yang sudah dan belum tersambung. |
| [`docs/api/team-a-extraction.md`](docs/api/team-a-extraction.md) | Kontrak ekstraksi Tim A. |
| [`docs/deploy.md`](docs/deploy.md) | Deploy ke server (VPS). |
| [`docs/dev/e2e-tanpa-model.md`](docs/dev/e2e-tanpa-model.md) | Uji end-to-end tanpa model bahasa. |
| [`landing/README.md`](landing/README.md) | Landing page dan maskot Jeli. |

Spesifikasi implementasi ada di `.kiro/specs/tor-rab-review-system/`. Perubahan requirement, design, dan tasks hanya dilakukan dengan persetujuan pemilik proyek.

## Jalankan dari source

<details>
<summary>Docker Compose, backend lokal, frontend lokal, dan pengujian</summary>

### Prasyarat

- Docker dan Docker Compose plugin (versi 2.24 atau lebih baru)
- Git
- Untuk pengembangan tanpa Docker: Python 3.11 untuk backend, dan Node.js 24 untuk frontend dan landing page.

### Menjalankan dengan Docker Compose

Butuh Docker Desktop yang sedang berjalan, serta port 5173, 8000, dan 6333 yang kosong. Build pertama memakan waktu lama karena image backend memuat PyTorch dan Docling.

**1. Siapkan `.env`**

```bash
cp .env.example .env
```

Ganti `POSTGRES_PASSWORD`, `REDIS_PASSWORD`, dan `JWT_SECRET` (minimal 32 karakter). Pakai huruf dan angka saja: kata sandi ini ditempel ke URL koneksi, jadi karakter seperti `@ : / #` merusaknya. `LLM_TEAM_A_*` dan `LLM_TEAM_B_*` (alamat, kunci, nama model) hanya dibutuhkan untuk menjalankan review AI. Jangan commit `.env`.

**2. Jalankan**

```bash
docker compose config --quiet   # cek konfigurasi; tanpa --quiet, isi .env tercetak ke layar
docker compose up --build -d
docker compose ps               # tunggu api, frontend, postgres, redis berstatus "healthy"
```

Compose berhasil start tidak otomatis berarti seluruh alur aplikasi terintegrasi; cek juga endpoint health `/api/v1/health`. Log satu service: `docker compose logs -f api`.

**3. Buat akun pertama**

Database baru belum berisi akun. Buat Super Admin; kata sandinya diminta lewat prompt dan tidak tampil di layar:

```bash
docker compose exec api python scripts/create_superadmin.py --username superadmin --nama "Admin Demo"
```

Masuk di <http://localhost:5173/masuk> memakai username dan kata sandi tersebut (username: huruf dan angka saja, 3 sampai 30 karakter, tidak membedakan huruf besar/kecil). Akun untuk peran lain dibuat dari menu Akun.

Akun Satker hanya bisa dibuat untuk unit yang ada di Master RO aktif. Untuk demo, isi 3 baris Master RO contoh (aman dijalankan berulang):

```bash
docker compose exec api python scripts/seed_master_ro_dummy.py
```

Setelah itu buat akun Satker dengan kode unit Eselon I `01` / Eselon II `12` (2 RO contoh) atau `11` / `12` (1 RO contoh).

**4. Mematikan**

```bash
docker compose down      # data dan akun tetap tersimpan
docker compose down -v   # menghapus SEMUA data, termasuk akun
```

Setelah `docker compose up --build`, buka:

- Landing page: <http://localhost:5173> (halaman utama; tombol **Masuk** membuka aplikasi di `/masuk`)
- Aplikasi: <http://localhost:5173/masuk> (nginx; request `/api/v1/...` diteruskan ke backend)
- API docs (Swagger): <http://localhost:8000/api/v1/docs>
- Qdrant: <http://localhost:6333>

PostgreSQL dan Redis hanya dapat diakses antar-container (`postgres:5432`, `redis:6379`), tidak di-publish ke host.

### Demo lengkap untuk presentasi

Container `frontend` hanya menampilkan fitur yang sudah tersambung ke backend. Progres review dan tabel acuan masih memakai data contoh, yang hanya aktif di `npm run dev` (lihat `docs/frontend/integrasi-backend.md`). Untuk memperlihatkan semuanya, biarkan backend berjalan di Docker dan jalankan frontend lewat dev server:

```bash
docker compose stop frontend   # kosongkan port 5173
cd frontend
npm ci
npm run dev
```

Buka <http://localhost:5173>. Pita "Mode data contoh" akan tampil di atas halaman. Login tetap memakai akun dari langkah 3. Data contoh tersimpan per tab browser, jadi menutup tab mengembalikannya ke keadaan awal.

### Menjalankan backend lokal

```bash
cd backend
python -m venv .venv
# Aktifkan virtual environment sesuai shell yang digunakan
python -m pip install -r requirements.txt
# Siapkan backend/.env berdasarkan backend/.env.example
python -m uvicorn app.main:app --reload
```

API docs (saat API berjalan): `/api/v1/docs`.

### Menjalankan frontend lokal

```bash
cd frontend
npm ci
npm run dev
```

Atur API base URL melalui konfigurasi frontend yang digunakan project; jangan memasukkan credential ke variabel `VITE_*` karena variabel tersebut dikirim ke browser.

### Pengujian

```bash
# Backend
cd backend && python -m pytest -q

# Frontend
cd frontend && npm ci && npm test && npm run lint && npm run build

# Landing page
cd landing && npm ci && npm run build
```

### Ingestion data acuan

API ROCAN menerima PDF dan membuat record dokumen acuan. Celery worker mengirim PDF/DOCX ke Doclingo (Docling kampus, per 100 halaman), mempertahankan chunks yang valid, membuat embedding Qwen3-Embedding-0.6B (di worker, atau lewat endpoint `EMBEDDING_API_URL` dengan model yang sama), lalu mengindeks payload ke Qdrant. Metadata status dicatat di PostgreSQL. Integrasi ini masih perlu verifikasi dengan service Docling/Qdrant yang benar-benar berjalan dan uji alur upload-to-retrieval sebelum dianggap end-to-end.

Konfigurasi terkait ada di `backend/app/core/config.py` dan environment. Jangan mengunggah file acuan/TOR/RAB, hasil ekstraksi, database lokal, vector store, atau data pribadi ke repository.

</details>

## Deploy ke server

Ringkasan untuk menjalankan Jeli di satu VPS dengan Docker Compose. Rinciannya (backup, pembaruan Qdrant, VPS bersama Komdigi, deploy otomatis) ada di [`docs/deploy.md`](docs/deploy.md).

**Kebutuhan:** Ubuntu 22.04/24.04, RAM minimal 16 GB, Docker Engine dengan Compose 2.24 atau lebih baru, dan domain yang mengarah ke server bila ingin HTTPS.

```bash
# 1. Ambil kode (repo privat: pakai akses git atau kirim dengan git archive)
git clone <url-repo> jeli && cd jeli

# 2. Buat .env server (jangan di-commit)
cp .env.example .env
echo 'COMPOSE_FILE=docker-compose.yml:docker-compose.prod.yml' >> .env
```

Ubah minimal di `.env`:

| Kunci | Isi |
|---|---|
| `POSTGRES_PASSWORD`, `REDIS_PASSWORD`, `JWT_SECRET` | acak: `openssl rand -hex 32` |
| `SITE_ADDRESS` | domain server (atau IP bila tanpa domain) |
| `CORS_ALLOWED_ORIGINS` | `["https://<domain>"]` |
| `OPENAI_API_BASE_URL`, `LLM_MODEL`, `OPENAI_API_KEY` | server model bahasa (vLLM) |
| `EMBEDDING_API_URL` | opsional; kosong berarti worker memuat model embedding sendiri |
| `DOCLING_BASE_URL`, `DOCLING_API_KEY` | layanan Doclingo; tanpa kunci, ingestion dokumen acuan gagal |

```bash
# 3. Bangun dan nyalakan (migrasi database berjalan otomatis)
docker compose up -d --build

# 4. Periksa
docker compose ps
curl -fsS https://<domain>/health          # VPS bersama Komdigi: http://127.0.0.1:8081/health

# 5. Akun pertama dan checklist
docker compose exec api python scripts/create_superadmin.py --username superadmin --nama "Admin Sistem"
docker compose exec api python scripts/import_checklist.py --username <rocan>
```

Setelah itu ROCAN mengisi Master RO, unit, dan kategori lewat UI, lalu mengunggah dokumen acuan. Memperbarui aplikasi: `git pull && docker compose up -d --build`.

**Pindah server:** ambil `pg_dump` database dan arsip volume `file_storage` dari server lama, pulihkan di server baru sebelum `docker compose up -d`. Tanpa itu, server baru mulai dari data kosong. Langkahnya ada di bagian Backup `docs/deploy.md`.

> Jangan jalankan `docker compose down -v` di server: `-v` menghapus database dan PDF.

## Struktur repository

| Direktori | Isinya |
|---|---|
| `backend/` | FastAPI, SQLAlchemy, Alembic, Celery: API, pipeline review, ingestion, dan klien model bahasa |
| `frontend/` | React, TypeScript, Vite: aplikasi Satker dan ROCAN, dilayani nginx |
| `landing/` | Landing page Jeli (Vite dan Three.js): situs statis dengan maskot 3D |
| `docs/` | PRD, kontrak API, status runtime, panduan deploy |
| `deploy/` | Lapisan Compose khusus server VPS |
| `.kiro/specs/` | Requirements, design, dan tasks sebagai sumber spesifikasi |
| `docker-compose.yml` | Stack development lokal (dasar untuk `docker-compose.prod.yml`) |

Dokumen sumber klien disimpan di luar repository (folder `dokumen-pendukung/` di-ignore oleh Git). Jangan commit dokumen TOR/RAB, checklist, regulasi, atau dataset tanpa memastikan izin distribusi.

Ruang `ml/` belum dibuat karena saat ini belum ada kode training yang siap dikelola di repository ini. Saat pengembangan model dimulai, tempatkan eksperimen dan evaluasi offline di `ml/`; dataset sensitif, checkpoint, dan model weights harus berada di storage terkontrol, bukan Git.

## Dibangun dengan

[FastAPI](https://fastapi.tiangolo.com/), [Celery](https://docs.celeryq.dev/), [PostgreSQL](https://www.postgresql.org/), [Redis](https://redis.io/), [Qdrant](https://qdrant.tech/), [Docling](https://github.com/docling-project/docling), [React](https://react.dev/), [Vite](https://vite.dev/), dan [Three.js](https://threejs.org/) untuk maskot di landing page. Model bahasa dipanggil lewat antarmuka kompatibel OpenAI, misalnya dengan [vLLM](https://github.com/vllm-project/vllm).

## Keamanan sebelum push

- Pastikan `.env`, credential, token, dokumen klien, workbook asli, file storage, dump database, dan artefak model tidak terlacak.
- `.gitignore` melindungi file baru, tetapi tidak otomatis menghapus file yang sudah ter-track.
- Repository ini bersifat privat sampai hak distribusi dokumen pendukung dan spesifikasi dipastikan.
- Ganti semua password/secret development sebelum deployment; jangan memakai nilai contoh.
- Push ke `main` yang lulus CI otomatis di-deploy ke VPS (lihat `.github/workflows/ci.yml`).

## Kontribusi

Repository ini dikelola tim Komdigi x UGM (AITF Batch 2). Ajukan perubahan lewat pull request ke `main`, dan pastikan CI lulus. Sertakan tangkapan layar untuk perubahan tampilan.

## Hak cipta

© 2026 Komdigi x UGM (AITF Batch 2). Semua hak dilindungi. Maskot dan logo Jeli adalah karya orisinal untuk proyek ini.
