# Development environment

Docker Compose untuk menjalankan **lingkungan pengembangan lokal** pipeline ekstraksi dokumen. Bukan konfigurasi production dan bukan permintaan agar DevOps kampus langsung deploy semua layanan.

## Layanan yang aktif dan terpakai

| Layanan | Status | Dipakai untuk |
|---|---|---|
| `api` (FastAPI) | Aktif | Upload PDF, memulai job, melihat status dan hasil |
| `qdrant` | Aktif dan terhubung | Menyimpan vector embeddings dan payload chunks |
| Docling kampus | Eksternal, dipanggil API | Ekstraksi dan hierarchical chunking |
| PostgreSQL | Optional profile, belum terintegrasi | Kandidat penyimpanan metadata/job ketika kode database ditambahkan |
| Redis | Optional profile, belum terintegrasi | Kandidat broker queue; saat ini belum ada Celery/worker |
| MinIO | Optional profile, belum terintegrasi | Kandidat object storage untuk PDF/artefak |

Compose aktif default menjalankan API, Qdrant, dan one-shot `init-dev-volumes`. Initializer menyiapkan direktori pada named volumes supaya dimiliki UID 10001 (`appuser`), lalu API dijalankan tanpa root. Ini memperbaiki kasus `PermissionError` saat API membuat `/data/api_data`. PostgreSQL/Redis/MinIO sengaja tidak dimasukkan ke default development run karena aplikasi belum menggunakannya; menyalakannya saja tidak membuat integrasi.

## Prasyarat

- Docker Engine + Docker Compose v2.
- Akses jaringan ke `https://dts-lab.web.id/docling`.
- Koneksi outbound ke Hugging Face saat pertama kali model embedding diunduh, atau model yang sudah di-cache/pre-staged.
- Kapasitas disk untuk container images, model cache, PDF unggahan, hasil Docling, dan data Qdrant.

## Menjalankan

Dari folder ini (`dev-environment`):

```powershell
Copy-Item .env.example .env
# Edit .env bila perlu. Jangan commit atau kirim file .env.
docker compose config
docker compose up -d --build api qdrant
docker compose ps
```

Endpoint lokal:

- Health: `http://127.0.0.1:8000/health`
- API docs: `http://127.0.0.1:8000/docs`
- Qdrant API/UI: `http://127.0.0.1:6333` dan dashboard `http://127.0.0.1:6333/dashboard`. Port dipublish hanya ke loopback host, bukan ke jaringan luar.

Untuk menerapkan port mapping bila container sudah berjalan, jalankan `docker compose up -d qdrant` dari folder ini. API di dalam Compose tetap mengakses Qdrant lewat `http://qdrant:6333`.

Lihat log API: `docker compose logs -f api`. Hentikan container: `docker compose down`. Named volumes tetap ada. Jangan gunakan `docker compose down -v` kecuali memang ingin menghapus data development.

`API_BIND_ADDRESS` default ke `127.0.0.1`, sehingga API hanya di-bind ke loopback host. Untuk akses dari komputer lain, jangan sekadar ubah ke `0.0.0.0`; atur firewall, autentikasi, dan akses jaringan sesuai kebijakan kampus terlebih dahulu.

## Optional services (hanya untuk eksperimen infrastruktur)

Compose memvalidasi semua interpolasi environment saat membaca file, termasuk service profile yang tidak aktif. Karena itu, service opsional memakai nilai development fallback agar `docker compose config` dan startup API+Qdrant tidak gagal jika `.env` tidak ada. Nilai fallback ini **hanya untuk eksperimen lokal**; sebelum menyalakan profile PostgreSQL/Redis/MinIO, salin `.env.example` menjadi `.env` dan ganti semua password dengan secret kuat.

```powershell
# PostgreSQL (belum digunakan aplikasi)
docker compose --profile data-services up -d postgres

# Redis (belum ada consumer/worker yang menggunakannya)
docker compose --profile future-queue up -d redis

# MinIO (belum ada upload/download adapter di aplikasi)
docker compose --profile future-object-storage up -d minio
```

Tidak ada port host yang dipublikasikan untuk ketiganya. Dari network Docker, hostnames-nya `postgres:5432`, `redis:6379`, dan `minio:9000`.

## Persistensi lokal

- `pipeline_data`: berkas upload, job JSON, raw Docling response, normalized JSONL/metadata.
- `qdrant_data`: koleksi vector Qdrant.
- `model_cache`: cache model embedding Hugging Face.
- `postgres_data`, `redis_data`, `minio_data`: hanya terpakai jika profile terkait dijalankan.

Ini data development lokal, bukan backup. Tidak ada backup/restore otomatis.

## Catatan pengembangan dan batasan

- API membuat `document_id` unik dan menjalankan job via thread pool in-process. Restart container dapat membuat job yang sedang berjalan tidak terpantau dengan benar; belum memakai durable queue.
- Metadata job saat ini disimpan sebagai file, bukan PostgreSQL.
- Source file dan hasil ekstraksi disimpan di volume lokal Docker, bukan object storage.
- Belum ada auth, role/tenant isolation, malware scanning, rate limiting, migrations, monitoring, atau retention management.
- API menggunakan service Docling kampus. Gunakan hanya dokumen yang diizinkan untuk dikirim ke layanan tersebut.
- Qdrant local dalam Compose ini cocok untuk development single-host, bukan HA production.
- Model `intfloat/multilingual-e5-small` diunduh oleh SentenceTransformers saat pertama kali digunakan; volume `model_cache` mempertahankan cache untuk run berikutnya.
- Untuk uji endpoint unggah, gunakan form-data di `/docs` atau Postman: `file` (File), `title` (Text), `category` (Text), dan opsional `document_id` sebagai prefix.

## Kerapian workspace

Compose, file `.env.example`, dan petunjuk environment dikumpulkan di folder ini. Kode aplikasi, dependency, dan tests tetap di `../pipeline/`; dataset/dokumen acuan dan notebook tidak dipindah atau diubah oleh konfigurasi ini.
