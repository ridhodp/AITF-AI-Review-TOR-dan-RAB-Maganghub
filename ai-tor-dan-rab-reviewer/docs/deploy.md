# Deploy ke Server (VPS)

Panduan menjalankan aplikasi di satu VPS memakai Docker Compose. Pengaturan khusus server ada di `docker-compose.prod.yml` dan dipakai **bersama** `docker-compose.yml`. Pengaturan development di laptop tidak berubah.

## Gambaran

```
Internet ──HTTPS 443──▶ caddy ──▶ frontend (nginx) ──/api/v1──▶ api ──┬──▶ postgres
                         (TLS otomatis)                                ├──▶ redis
                                                                       └──▶ qdrant
                                              celery_worker ───────────┘   (pipeline)
                                              migrate (sekali jalan sebelum api)
```

| | Development (laptop) | Produksi (`docker-compose.prod.yml`) |
|---|---|---|
| Port terbuka ke luar | 8000, 5173, 6333 | **hanya 80/443 (Caddy)** |
| HTTPS | tidak | otomatis (Let's Encrypt) |
| Migration | dijalankan `api` setiap menyala | layanan `migrate`, sekali sebelum `api` |
| Swagger `/api/v1/docs` | menyala | **mati** (`ENABLE_API_DOCS=false`) |
| Worker uvicorn | 1 | `API_WORKERS` (bawaan 2) |
| Memori worker Celery | tanpa batas | `WORKER_MEMORY_LIMIT` (bawaan 6g), proses didaur ulang di `WORKER_MAX_MEMORY_PER_CHILD_KB` |
| Log Docker | tanpa batas | 3 × 10 MB per layanan |
| Restart | `unless-stopped` | `always` |

## Kebutuhan server

- Ubuntu 22.04/24.04 LTS, **RAM minimal 16 GB** (worker memuat model embedding, kecuali `EMBEDDING_API_URL` diisi; konversi PDF dikerjakan Doclingo), 4–8 vCPU, SSD 100 GB+.
- Docker Engine dan plugin Docker Compose versi **2.24 atau lebih baru** (dibutuhkan untuk `!reset`/`!override`). Cek dengan `docker compose version`.
- Sebuah **domain** yang DNS A record-nya mengarah ke IP server.
- Firewall hanya membuka SSH (22), HTTP (80), dan HTTPS (443):
  ```bash
  sudo ufw allow 22 && sudo ufw allow 80 && sudo ufw allow 443 && sudo ufw enable
  ```

## Deploy pertama

**1. Ambil kode**
```bash
git clone <url-repo> tor-rab-ai-reviewer && cd tor-rab-ai-reviewer
```

**2. Buat `.env` server** (jangan pernah di-commit)
```bash
cp .env.example .env
```
Ubah minimal:

| Kunci | Isi |
|---|---|
| `POSTGRES_PASSWORD`, `REDIS_PASSWORD` | acak dan kuat: `openssl rand -hex 32` (bukan `-base64`: karakter `/` merusak `DATABASE_URL` dan `REDIS_URL`) |
| `JWT_SECRET` | acak, minimal 32 karakter: `openssl rand -hex 32`. **Berbeda** dari laptop |
| `SITE_ADDRESS` | domain server, mis. `tor-rab.contoh.go.id` |
| `CORS_ALLOWED_ORIGINS` | buka komentarnya, isi `["https://<domain>"]` |
| `OPENAI_API_BASE_URL`, `LLM_MODEL`, `OPENAI_API_KEY` | alamat dan kunci server LLM (vLLM), bila sudah ada |
| `DOCLING_BASE_URL`, `DOCLING_API_KEY` | `https://dts-lab.web.id/doclingo` dan kunci agen Doclingo dari admin BTD UGM (tanpa kunci, ingestion dokumen acuan gagal 401) |

Tambahkan satu baris agar setiap perintah `docker compose` di server otomatis memakai kedua file (mencegah lupa `-f` lalu tanpa sengaja menjalankan mode development):
```bash
echo 'COMPOSE_FILE=docker-compose.yml:docker-compose.prod.yml' >> .env
```

**3. Bangun dan nyalakan**
```bash
docker compose up -d --build
```
Build pertama memakan waktu (torch, Docling). Urutan menyala otomatis: postgres/redis → `migrate` → `api` → `frontend` → `caddy`.

**4. Periksa**
```bash
docker compose ps                      # migrate: Exited (0); lainnya: running/healthy
docker compose logs migrate            # harus berakhir tanpa error
curl -fsS https://<domain>/health                 # {"status":"ok",...}
curl -s https://<domain>/api/v1/health/ready        # status tiap dependensi
```
Pada `/api/v1/health/ready`, `postgres`/`redis` harus `ok` (bila tidak, respons 503); `qdrant`/`docling` `ok` atau `degraded`. Isinya hanya status, tanpa detail error, jadi aman terbuka.

**5. Akun pertama**
```bash
docker compose exec api python scripts/create_superadmin.py --username superadmin --nama "Admin Sistem"
```
Akun Satker hanya bisa dibuat untuk unit yang ada di Master RO **aktif**, jadi ROCAN perlu mengisi dan menerbitkan Master RO lebih dulu. Untuk server demo, `scripts/seed_master_ro_dummy.py` mengisi 3 baris contoh. **Jangan jalankan di server produksi sungguhan.**

**Isi checklist klien** ("Checklist Reviu Analisis.xlsx"). Isinya tertulis langsung di `backend/scripts/import_checklist.py` (izin menyimpannya di repo sudah ada), jadi tidak perlu berkas. Jalankan `--dry-run` lebih dulu untuk melihat ringkasannya:

```bash
docker compose exec api python scripts/import_checklist.py --username <rocan> --dry-run
docker compose exec api python scripts/import_checklist.py --username <rocan>
```

- `--username` boleh dilewati bila hanya ada satu akun ROCAN aktif.
- Aman dijalankan berulang: item yang kode dan pertanyaannya sudah ada dilewati, begitu pula kategori yang sudah punya deskripsi atau kriteria.
- Kriteria Screening 2 dan deskripsi kategori masuk ke halaman **Kategori**, bukan ke checklist. Nama kategori tidak diubah.
- Tambahkan `--replace` bila server sudah berisi checklist uji: isi skrip menjadi isi utuh checklist. Item lain dinonaktifkan (bukan dihapus), dan deskripsi serta kriteria kategori diganti.
- Kode item unik di satu checklist. Bila checklist di server diisi dengan versi lama skrip (saat bagian I dan III masih item buatan ROCAN), skrip berhenti tanpa mengubah apa pun dan menyarankan `--reset`.
- `--reset` **menghapus semua pengajuan** (beserta run, hasil review, dan file PDF-nya, termasuk yang tertahan "Menunggu reviu"), semua versi checklist, dan semua pemeriksaan bawaan, lalu mengisi ulang checklist dari skrip. Akun, Master RO, unit, dokumen acuan, dan kategori tidak disentuh. **Hanya untuk server berisi data uji.** Lihat daftarnya dulu:

  ```bash
  docker compose exec api python scripts/import_checklist.py --reset --dry-run
  docker compose exec api python scripts/import_checklist.py --reset --konfirmasi
  ```
- Untuk mengubah isi checklist (mis. workbook baru dari klien), sunting daftar di bagian atas skrip lalu jalankan lagi.

## VPS bersama Komdigi

Server tim B (`timb@187.124.141.143`) dipakai beberapa tim dalam satu Docker. Port 80 dipegang nginx milik server dan belum ada domain, jadi `deploy/vps-komdigi.yml` ditambahkan sebagai lapisan ketiga:

- Caddy tidak dinyalakan; frontend dibuka di `APP_PORT` (bawaan 8081) tanpa HTTPS: `http://187.124.141.143:8081`.
- Project, volume, dan jaringan berawalan `timb-` (mis. `timb-tor-rab_postgres_data`), jadi perintah backup di bawah memakai nama itu.

Aplikasi ada di `/workspaceugm/timb/tor-rab-ai-reviewer`, dan `.env`-nya berisi:
```bash
COMPOSE_FILE=docker-compose.yml:docker-compose.prod.yml:deploy/vps-komdigi.yml
SITE_ADDRESS=187.124.141.143   # wajib diisi walau Caddy mati
```
Repo ini privat, jadi kode dikirim dari laptop, bukan `git clone`:
```bash
git archive origin/main | ssh timb@187.124.141.143 "tar -x -C /workspaceugm/timb/tor-rab-ai-reviewer"
ssh timb@187.124.141.143 "cd /workspaceugm/timb/tor-rab-ai-reviewer && docker compose up -d --build"
```
Untuk HTTPS, minta domain ke Komdigi lalu arahkan nginx server ke `127.0.0.1:8081`, atau nyalakan Caddy (`--profile https`) bila port 80/443 diberikan ke aplikasi ini.

## Memperbarui aplikasi

```bash
git pull
docker compose up -d --build
```
`migrate` otomatis menjalankan migration baru sebelum `api` menyala. Bila migration gagal, `api` tidak menyala dan versi lama tidak tertimpa skema setengah jadi. Periksa `docker compose logs migrate`.

### Memperbarui versi Qdrant

Versi image Qdrant dipasang di `docker-compose.yml` dan harus **1.10 atau lebih baru**: `qdrant-client` memanggil `POST /collections/<nama>/points/query`, yang tidak ada di server 1.9.x (pencarian acuan gagal dengan `404 Not Found` tanpa isi). Pada gejala itu `review_request` tetap sukses, tetapi item `llm_rag` dan kategorisasi berjalan tanpa dokumen acuan; cari `pencarian acuan ... gagal` di `docker compose logs celery_worker`.

Data di volume `qdrant_data` dibaca langsung oleh versi baru (diuji dari 1.9.2 ke 1.12.6, termasuk lewat 1.10.1). Karena deploy otomatis menjalankan `docker compose up -d --build`, image baru ditarik saat merge. Sebelum merge perubahan versi Qdrant, simpan salinan volumenya agar bisa kembali ke versi lama:
```bash
cd /workspaceugm/timb/tor-rab-ai-reviewer
docker compose stop qdrant
docker run --rm -v timb-tor-rab_qdrant_data:/data -v /srv/backup:/backup alpine \
  tar czf /backup/qdrant-$(date +%F).tar.gz -C /data .
docker compose start qdrant
```
(Nama volume di VPS bersama berawalan `timb-`; di server lain `tor-rab-ai-reviewer_qdrant_data`. Cek dengan `docker volume ls | grep qdrant`.) Setelah deploy, `curl -s http://127.0.0.1:8081/api/v1/health/ready` harus menampilkan `qdrant` `ok`. Server yang sudah naik versi tidak bisa kembali ke 1.9.2 tanpa memulihkan salinan ini.

## Backup

Data ada di tiga tempat. **Backup database dan PDF harus diambil bersamaan**, karena database menyimpan alamat file PDF.

| Data | Volume | Cara |
|---|---|---|
| Database (akun, pengajuan, hasil review, Master RO) | `tor-rab-ai-reviewer_postgres_data` | `pg_dump`, lihat di bawah |
| PDF TOR/RAB dan dokumen acuan | `tor-rab-ai-reviewer_file_storage` | arsip `tar` dari volume |
| Vektor Qdrant | `tor-rab-ai-reviewer_qdrant_data` | bisa dibangun ulang dengan re-ingest dokumen acuan; backup opsional |

Jalankan dari folder aplikasi (tempat `.env` berada), hasilnya disimpan ke `/srv/backup`:
```bash
mkdir -p /srv/backup
cd ~/tor-rab-ai-reviewer
STAMP=$(date +%F)
docker compose exec -T postgres \
  sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > /srv/backup/db-$STAMP.dump
docker run --rm -v tor-rab-ai-reviewer_file_storage:/data -v /srv/backup:/backup alpine \
  tar czf /backup/storage-$STAMP.tar.gz -C /data .
```
Jadwalkan harian (cron), salin ke lokasi lain (bukan disk yang sama), dan **uji restore** sesekali di server cadangan:
```bash
cd ~/tor-rab-ai-reviewer
docker compose exec -T postgres sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists' < /srv/backup/db-YYYY-MM-DD.dump
```

## Perintah sehari-hari

| Keperluan | Perintah |
|---|---|
| Status | `docker compose ps` |
| Log API / worker | `docker compose logs -f api` / `docker compose logs -f celery_worker` |
| Restart satu layanan | `docker compose restart api` |
| Matikan semua (data tetap) | `docker compose down` |

⚠️ **Jangan** `docker compose down -v` di server: `-v` menghapus semua volume, termasuk database dan PDF.

## Catatan

- Swagger dimatikan di produksi. Untuk mencoba API, gunakan lingkungan development.
- Batas upload: Caddy 110 MB per request, Nginx frontend 100 MB, aplikasi 20 MB per file TOR/RAB dan 100 MB per dokumen acuan.
- Lint frontend (task 23.2) dikelola tim frontend.

## CI dan deploy otomatis (GitHub Actions)

`.github/workflows/ci.yml` menjalankan tes, lint, dan build frontend serta `pytest` backend (dengan PostgreSQL) untuk setiap PR ke `main`. Setiap push ke `main` yang lulus langsung di-deploy ke VPS Komdigi oleh job `deploy`. Deploy ulang manual: tab **Actions → CI → Run workflow** pada `main`.

Alur job `deploy`:

```
git archive HEAD ──ssh (kunci VPS_DEPLOY_KEY)──▶ /workspaceugm/timb/deploy.sh
                                                  ├─ ekstrak ke tor-rab-ai-reviewer.new, salin .env
                                                  ├─ docker compose config (gagal → server tidak disentuh)
                                                  ├─ tukar folder; versi sebelumnya di tor-rab-ai-reviewer.prev
                                                  └─ docker compose up -d --build, tunggu /health
```

- Kunci deploy adalah pasangan kunci khusus, bukan kunci pribadi anggota tim. Private key ada di secret repo `VPS_DEPLOY_KEY`. Public key ada di `~/.ssh/authorized_keys` akun `timb` dengan awalan `restrict,command="/workspaceugm/timb/deploy.sh"`, jadi kunci ini hanya bisa menjalankan skrip deploy, tanpa shell.
- `deploy/vps-deploy.sh` adalah sumber skrip tersebut. Bila diubah, salin manual ke `/workspaceugm/timb/deploy.sh`, karena salinan di server sengaja berada di luar folder aplikasi.
- Siapa pun yang bisa merge ke `main` dapat menjalankan kode di server. Aktifkan branch protection (Settings → Branches → `main`): wajib PR, wajib lulus `frontend` dan `backend`.
- Kembali ke versi sebelumnya (manual, di server):
  ```bash
  cd /workspaceugm/timb
  mv tor-rab-ai-reviewer tor-rab-ai-reviewer.gagal && mv tor-rab-ai-reviewer.prev tor-rab-ai-reviewer
  cd tor-rab-ai-reviewer && docker compose up -d --build
  ```
- Mencabut akses deploy: hapus baris `github-actions-deploy-timb` dari `~/.ssh/authorized_keys` dan hapus secret `VPS_DEPLOY_KEY`.
