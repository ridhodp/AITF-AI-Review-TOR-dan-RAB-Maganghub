# Ekstraksi Dokumen Acuan (Pipeline A) — Tim B (Obsolete, sudah tidak digunakan)

Repository modul ekstraksi dan pengindeksan dokumen acuan untuk **Aplikasi Review TOR & RAB Berbasis AI** (AITF Komdigi x UGM Batch 2 2026).

---

## 📌 Ringkasan

Pipeline A bertugas memproses dokumen-dokumen acuan regulasi (RPJMN, Renstra, RKP, PMK/SBM, Perpres, dll.) menggunakan **Docling** menjadi format terstruktur ber-provenance tinggi (JSONL, JSON, Markdown), kemudian melakukan chunking dan pengindeksan vektor ke database Qdrant dengan embedding `intfloat/multilingual-e5-small`.

Hasil ekstraksi dan indeks ini menjadi basis pengetahuan (*knowledge base*) yang akan disitasi secara presisi oleh Pipeline B (evaluator TOR & RAB).

---

## 📁 Struktur Repositori

```text
ekstraksi-dokumen-acuan/
├── dev-environment/                          # Docker Compose lingkungan development lokal (API + Qdrant)
│   ├── docker-compose.yml                    # Konfigurasi container API, Qdrant, dan volumes
│   ├── .env.example                          # Template konfigurasi environment
│   └── README.md                             # Dokumentasi detail dev-environment
├── pipeline/                                 # Modul utama Pipeline A
│   ├── api.py                                # Backend API FastAPI (/v1/ingest, /v1/jobs, dll.)
│   ├── pipeline.py                           # CLI ekstraksi Docling → Embeddings → Qdrant
│   ├── Dockerfile                            # Docker image untuk service API pipeline
│   ├── requirements.txt                      # Dependensi Python
│   ├── tests/                                # Unit tests (pytest)
│   └── README.md                             # Dokumentasi teknis pipeline
├── api/                                      # Prototipe API ekstraksi lokal awal
├── docling_output/                           # Contoh output hasil ekstraksi Docling
├── extractor-dokumen-acuan.ipynb             # Notebook interaktif ekstraksi Docling
├── .gitignore
└── README.md
```

---

## 🚀 Panduan Menjalankan Lingkungan Pengembangan (Development Environment)

Karena Qdrant berjalan secara **lokal** (belum menggunakan server Qdrant terpusat), disarankan untuk menjalankan seluruh komponen menggunakan **Docker Compose** dari folder `dev-environment/`. Konfigurasi ini secara otomatis menghubungkan API, Qdrant lokal, volume persistensi data, dan cache model embedding.

### 1. Prasyarat

- [Docker Engine & Docker Compose v2](https://docs.docker.com/get-docker/) terinstal dan aktif.
- Koneksi internet (untuk akses Docling kampus di `https://dts-lab.web.id/docling` dan unduhan awal model embedding Hugging Face).

---

### 2. Menjalankan Semua Komponen via Docker Compose (Direkomendasikan)

Langkah ini akan menyalakan container **FastAPI (`api`)** dan **Qdrant Vector DB (`qdrant`)**:

#### Langkah 1: Masuk ke folder `dev-environment`
```powershell
cd dev-environment
```

#### Langkah 2: Buat file konfigurasi `.env`
Salin template `.env.example` menjadi `.env`:
- **Windows (PowerShell):**
  ```powershell
  Copy-Item .env.example .env
  ```
- **Linux / macOS / Git Bash:**
  ```bash
  cp .env.example .env
  ```
*(Catatan: Nilai default di `.env.example` sudah disesuaikan untuk development lokal).*

#### Langkah 3: Build dan jalankan container
Jalankan service `api` dan `qdrant` di latar belakang (*detached mode*):
```powershell
docker compose up -d --build api qdrant
```

#### Langkah 4: Verifikasi status container
```powershell
docker compose ps
```
Pastikan service `api` dan `qdrant` berstatus `Up` / `healthy`.

---

### 3. URL Layanan Lokal

Setelah container berjalan:

| Layanan | URL | Keterangan |
|---|---|---|
| **API Swagger UI** | [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs) | Dokumentasi interaktif untuk upload dan uji endpoint |
| **API Health Check** | [http://127.0.0.1:8000/health](http://127.0.0.1:8000/health) | Status kesiapan API (`{"status": "ok"}`) |
| **Qdrant Web UI / Dashboard** | [http://127.0.0.1:6333/dashboard](http://127.0.0.1:6333/dashboard) | Dashboard visual koleksi vektor Qdrant |
| **Qdrant REST API** | [http://127.0.0.1:6333](http://127.0.0.1:6333) | Endpoint REST Qdrant lokal |

---

### 4. Uji Coba Ekstraksi dan Pengindeksan Dokumen

#### A. Melalui Swagger UI:
1. Buka [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs) di browser.
2. Buka endpoint `POST /v1/ingest`, klik **Try it out**.
3. Masukkan file PDF, `title` (misal: `RPJMN 2025-2029`), dan `category` (misal: `RPJMN`).
4. Klik **Execute**. API akan mengembalikan `job_id` dan `document_id`.
5. Pantau status pekerjaan pada `GET /v1/jobs/{job_id}` hingga bernilai `success`.
6. Cek hasil vektor yang tersimpan di Qdrant Dashboard pada [http://127.0.0.1:6333/dashboard](http://127.0.0.1:6333/dashboard).

#### B. Melalui cURL:
```powershell
curl.exe -X POST http://127.0.0.1:8000/v1/ingest `
  -F "file=@path/ke/dokumen.pdf" `
  -F "title=RPJMN 2025-2029" `
  -F "category=RPJMN"
```

---

### 5. Menghentikan Layanan

Untuk menghentikan container tanpa menghapus data yang tersimpan:
```powershell
docker compose down
```
*(Data volume Qdrant, berkas unggahan, dan model cache tetap tersimpan di Docker named volumes).*

---

### 6. Alternatif: Menjalankan CLI Pipeline Langsung dari Host

Jika Anda ingin menjalankan script `pipeline.py` secara langsung dari terminal host (tanpa container API), Anda tetap memerlukan container **Qdrant**:

```powershell
# 1. Pastikan Qdrant aktif di dev-environment
cd dev-environment
docker compose up -d qdrant

# 2. Masuk ke folder pipeline dan aktifkan environment Python
cd ../pipeline
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 3. Jalankan pipeline (hubungkan ke Qdrant lokal di 127.0.0.1:6333)
$env:QDRANT_URL = "http://127.0.0.1:6333"
python pipeline.py "path/ke/dokumen.pdf" --title "RPJMN 2025-2029" --category RPJMN --async-docling
```

---

### 7. Menjalankan Unit Test

Untuk memverifikasi fungsionalitas modul pipeline dan API:
```powershell
# Dari root repositori
$env:PYTHONPATH = "pipeline"
python -m pytest pipeline/tests
```
