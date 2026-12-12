# Implementation Plan: Sistem Review TOR dan RAB Berbasis RAG

## Overview

Rencana implementasi diturunkan dari `docs/prd.md` (PRD v2), `requirements.md`, `design.md`, dan `docs/api/contract.md`. Butir `[x]` yang ditulis sebelum 27 Oktober 2026 tetap tercatat apa adanya; butir lanjutan menyesuaikannya dengan PRD v2 (mis. Master RO dataset, field pengajuan baru, `/api/v1`).

Status checkbox:

- `[x]` selesai **dan** terverifikasi (tes/perintah dijalankan).
- `[~]` kode sebagian ada atau sedang berjalan, belum terverifikasi terhadap requirement terbaru.
- `[ ]` belum dikerjakan.
- `*` setelah checkbox = opsional untuk MVP.
- **Blocked** = menunggu keputusan pada PRD §17 (OQ-nn) atau data dari pihak lain.

Checkbox hanya diubah menjadi `[x]` setelah verifikasi nyata.

## Tasks

- [x] 1. Project Scaffolding dan Infrastruktur
  - [x] 1.1 Inisialisasi struktur direktori backend FastAPI dan konfigurasi environment
    - Struktur `app/api/`, `app/core/`, `app/models/`, `app/schemas/`, `app/services/`, `app/tasks/`; `app/core/config.py` (Pydantic Settings); `requirements.txt` dipin.
    - _Requirements: 1.1, 1.5_
  - [x] 1.2 Inisialisasi struktur direktori frontend React + TypeScript
    - Vite + TypeScript; `src/api/client.ts` Axios dengan interceptor JWT.
    - _Requirements: 1.1, 1.4_
  - [x] 1.3 Buat `docker-compose.yml` untuk seluruh stack lokal
    - Services `api`, `celery_worker`, `postgres`, `redis`, `qdrant`; Docling eksternal, tidak disertakan.
    - _Requirements: 4.1, 6.1_

- [x] 2. Database Schema dan Migrations
  - [x] 2.1 Implementasi SQLAlchemy ORM models untuk entitas MVP awal
    - Catatan: entitas PRD v2 (dataset Master RO, review run, tahap pipeline, tabel acuan, kurasi) ditambahkan pada task 6, 13–18.
    - 4 Nov 2026: semua kolom enum kini menyimpan VALUE (`values_callable=enum_values`), sebelumnya NAME sehingga ditolak PostgreSQL; dijaga `tests/test_enum_columns.py`.
    - _Requirements: 2.1, 3.1, 5.3, 7.1, 9.1_
  - [x] 2.2 Setup Alembic dan migration manual checklist (`c6f3a91d2b70`)
  - [x]* 2.3 Tests untuk model/database

- [x] 3. Autentikasi dan RBAC
  - [x] 3.1 JWT security layer dan endpoint login/refresh/logout (`/api/v1/auth/*`)
    - _Requirements: 1.1, 1.2, 1.3_
  - [x] 3.2 RBAC dependency `get_current_user` dan `require_role(*roles)`
    - `require_role` menolak nama peran tak dikenal saat startup; role non-`UserRole` → 500 (bug), bukan 403.
    - _Requirements: 1.5, 2.1_
  - [x]* 3.3 Property test RBAC (Property 8)
  - [x]* 3.4 Unit tests autentikasi
  - [x] 3.5 Endpoint `GET /api/v1/auth/me`
    - Kembalikan `UserResponse` termasuk peran dan unit (contract §3.1). Tes: semua peran, tanpa token, refresh token sebagai Bearer, akun nonaktif.
    - _Requirements: 1.6_

- [~] 4. Checkpoint — Infrastruktur Dasar
  - Tes tahap 1–3 lulus; Docker Compose belum stabil (lihat task 23).

- [ ] 5. Super Admin: Manajemen Pengguna
  - [x] 5.1 API CRUD pengguna (`/api/v1/users`), soft-delete + revoke sessions
    - `user_id` divalidasi sebagai UUID (422). Diketahui: `null` untuk field wajib pada `PUT` → 409 menyesatkan.
    - _Requirements: 2.1–2.6_
  - [x] 5.2 Halaman ManageUsersPage
  - [x]* 5.3 Unit tests user management API
  - [x] 5.4 Unit Eselon I/II pada akun Satker
    - Kolom `unit_eselon1_code/name`, `unit_eselon2_code/name` + migration; wajib bila `role=satker`; validasi pasangan terhadap `GET /master-data/units` dataset aktif; Satker tidak dapat mengubah unitnya.
    - Perubahan unit tidak mengubah snapshot pengajuan lama.
    - 14 Nov 2026: pasangan kode divalidasi terhadap baris Master RO aktif (tahun mana pun), nama unit diambil dari Master RO; pada update hanya bila unit/peran berubah.
    - Selesai (4 Nov 2026): wajib untuk Satker dan kosong untuk peran lain, dicek pada kondisi akhir akun (create/update) → 422; submit oleh Satker tanpa unit → 422. Kolom, larangan ubah unit sendiri, dan snapshot sudah terpenuhi.
    - **Belum**: validasi terhadap daftar unit Master RO (menunggu desain ulang task 6).
    - _Requirements: 2.7, 2.8, 2.9_
  - [ ] 5.5 ManageUsersPage: pilih unit Eselon I/II untuk akun Satker
    - _Requirements: 2.7_
  - [x] 5.6 Skrip bootstrap super admin pertama (`backend/scripts/create_superadmin.py`)
    - Password lewat prompt tersembunyi atau env `SUPERADMIN_PASSWORD`; validasi = `UserCreate`; menolak bila sudah ada super admin kecuali `--allow-additional`. Diuji end-to-end ke PostgreSQL lokal.

- [~] 6. Master RO (master pilihan dropdown pengajuan)
  - **Keputusan 14 Nov 2026**: Master RO diisi **manual per baris oleh ROCAN lewat form** (impor CSV/XLSX dihapus dari scope); **satu tabel** `master_ro_rows` per tahun anggaran (tabel dataset dan issue dihapus); baris baru **tersembunyi** sampai diaktifkan; data awal lewat skrip seed.
  - [x] 6.1 (Legacy) API CRUD RO tunggal `/api/master-ro`
    - Sudah dihapus.
  - [x] 6.2 (Legacy) Halaman ManageMasterROPage
    - Digantikan halaman Master RO baru (6.8).
  - [x] 6.3 Model dan migration Master RO satu tabel
    - Migration `0003`: `fiscal_year`, `is_active` (bawaan false), `created_by`, `created_at`, `updated_at`; kombinasi tahun + hierarki + pasangan unit unik; tabel `master_ro_datasets`/`master_ro_issues` dan enum-nya dihapus; data lama dipindahkan (dataset aktif → baris aktif; draf tahun tanpa data aktif → tersembunyi; salinan usang dibuang). Downgrade tersedia. Kode disimpan sebagai string.
    - _Requirements: 8.1, 8.3_
  - [x] 6.4 API kelola baris (ROCAN)
    - `GET/POST /master-data/rows`, `PUT/DELETE /master-data/rows/{id}`, `POST .../{id}/activate|deactivate`, `POST /master-data/fiscal-years/{tahun}/activate` (kontrak §3.3.3). Kombinasi kembar → 409; baris yang sudah dipakai pengajuan tidak bisa diubah/dihapus (409), hanya dinonaktifkan.
    - _Requirements: 8.1, 8.5_
  - [x] 6.5 ~~API impor dan aktivasi dataset~~ (dihapus dari scope; diganti 6.4)
  - [x] 6.6 API baca cascading dan unit
    - `fiscal-years`, `units`, `programs`, `activities`, `kros`, `ros` dengan seluruh kode induk wajib; Satker difilter per baris berdasarkan **pasangan Unit Eselon I + II** (kode Eselon II tidak unik antar-Eselon I); baris ber-issue tidak tampil.
    - 11 Nov 2026: `api/master_ro.py`, `services/master_ro_service.py`; tes integrasi PostgreSQL. Super Admin hanya `fiscal-years` dan `units`. Pengecekan unit di `POST /review-requests` ikut diperbaiki ke pasangan Eselon I + II.
    - _Requirements: 8.6, 8.7, 8.8_
  - [ ]* 6.7 Property tests filter unit (Property 12)
    - _Requirements: 8.7_
  - [ ] 6.8 Halaman Master RO (frontend): form tambah/ubah baris, tabel baris dengan status tampil/tersembunyi, tombol aktifkan/nonaktifkan dan "terbitkan tahun"; ganti halaman unggah dataset
    - _Requirements: 8.1, 8.10_
  - [~] 6.9 Skrip seed data awal Master RO (RENJA 2026 dan 2027)
    - 14 Nov 2026: `scripts/seed_master_ro_dummy.py` mengisi 3 baris contoh untuk development/demo (bukan data RENJA asli). Seed data asli masih menunggu.
    - **Data task**: membaca file RENJA sekali untuk mengisi baris awal (tersembunyi), lalu ROCAN memeriksa dan menerbitkan. Pisahkan kode dan nama pada tanda hubung pertama dan pangkas spasi; baris tanpa Unit Eselon II dilaporkan, bukan dimasukkan.
    - _Requirements: 8.1, 8.4_

- [x] 7. File Storage Service
  - [x] 7.1 Abstraksi FileStorageService lokal (S3-compatible opsional); path relatif
    - _Requirements: 3.1, 6.1_

- [ ] 8. Satker: Pengajuan Review Request
  - [x] 8.1 API pengajuan dan resubmisi (skema lama `nama_program`, `master_ro_id`, `deskripsi_program`)
    - Diselaraskan pada task 8.6.
  - [x] 8.2 Property test validasi file upload (Property 3)
  - [x] 8.3 Property test batas resubmisi (Property 4)
  - [x] 8.4 Property test version number monoton (Property 10)
  - [x] 8.5 SubmitRequestPage dan ReviewRequestListPage (skema lama)
    - Diselaraskan pada task 8.9.
  - [~] 8.6 Migrasi skema pengajuan ke PRD v2
    - Field `title`, `description`, `fiscal_year`, `master_ro_row_id`, `proposal_category` (K1–K4); validasi baris (dataset aktif, tanpa issue, unit cocok); turunkan unit/prioritas di server; snapshot hierarki; simpan `sha256` berkas; migration data lama.
    - Pengajuan memicu review otomatis (K-25, task 17.2).
    - Kode dan tes unit ada; belum diuji ke PostgreSQL karena butuh data Master RO.
    - Resubmisi hanya dari versi terbaru (versi yang sudah punya turunan → 409) dan baris dikunci `FOR UPDATE`.
    - 11 Nov 2026: `GET /review-requests` mendukung filter hierarki (dari snapshot), kategori, rentang tanggal (WIB, inklusif), dan paginasi `limit`/`offset` + `X-Total-Count`; diuji ke PostgreSQL. Frontend masih menyaring di browser (task 20.4) sampai beralih ke query server.
    - _Requirements: 3.1, 3.9, 3.10, 3.11, 3.12, 3.13_
  - [x] 8.7 Endpoint `GET /review-requests/{id}/documents/{tor|rab}` dan `GET /review-requests/{id}/versions`
    - Tanpa path storage pada respons; Satker lain → 404.
    - Peran selain Satker/ROCAN → 403 sebelum lookup ID; nama file di `Content-Disposition` di-encode (RFC 6266); versi ditelusuri dari akar ke semua turunan. Tes unit dengan DB palsu.
    - _Requirements: 3.14, 13.4, 13.6_
  - [ ]* 8.8 Property tests: Property 11 (isolasi kepemilikan) dan Property 12 (validasi hierarki)
    - _Requirements: 3.9–3.11, 13.6_
  - [ ] 8.9 SubmitRequestPage v2: dropdown cascading + kategori usulan + judul/deskripsi
    - _Requirements: 3.1, 3.12, 8.6_

- [x] 9. Status Transition dan Notifikasi Backend
  - Notifikasi (9.3–9.6) dihapus dari scope pada 9 Nov 2026: endpoint, service, task Celery, tabel (migration `0002`), dan SMTP dihapus.
  - [x] 9.1 Mesin transisi status Review_Request
    - 4 Nov 2026: `NameError` di `transition_status_by_id` diperbaiki; transisi `gagal → dalam_proses` (retry-review, K-25) ditambahkan.
  - [x] 9.2 Property test transisi status (Property 5)
  - [x] ~~9.3 Notification Service, Celery task email, `/api/notifications`~~ (dihapus)
  - [x] ~~9.4 Property test notifikasi per perubahan status (Property 7)~~ (dihapus)
  - [x] ~~9.5 Komponen NotificationBell (polling)~~ (dihapus; komponen frontend dibersihkan saat pekerjaan frontend)
    - _Requirements: 9.4, 9.5_
  - [x] ~~9.6 Endpoint `GET /notifications/unread-count`~~ (dihapus)
    - _Requirements: 9.4_

- [~] 10. Checkpoint — Core API dan Notifikasi

- [ ] 11. Checklist Management — Manual
  - [x] 11.1 API CRUD checklist manual khusus ROCAN (JSON)
    - Termasuk `GET /checklists/{id}` dan paginasi daftar (14 Nov 2026).
    - 18 Nov 2026: penyimpanan sebagian. `screening_1_items`/`screening_2_items` boleh `null` (POST: disimpan kosong; PUT: tidak diubah); `[]` → 422; aktivasi versi yang screening-nya masih kosong → 422; `activate` bawaan `false`; `item_id` unik antar-screening termasuk screening tersimpan yang tidak dikirim. Respons memuat `is_complete` dan `in_use`; `DELETE /checklists/{id}` untuk versi yang tidak aktif dan belum dipakai review.
    - _Requirements: 7.1–7.7_
  - [ ]* 11.2 Property/unit tests CRUD, role guard, versioning, active-singleton (Property 9)
  - [x] 11.3 ManageChecklistPage
    - Form manual versi dan item; tanpa uploader XLSX.
    - 20 Nov 2026: halaman berbentuk tabel per item (filter, urut kolom, halaman, atur urutan, panel lihat/ubah/tambah, status aktif/nonaktif tanpa hapus). Versi dikelola otomatis di backend (`/checklist/items`, kontrak §3.7.1).
    - _Requirements: 7.1–7.6_
  - [~] 11.4 XLSX parser/import — ditunda (bukan MVP)
  - [x] 11.5 Tambah field item `section`, `method`, `executor`; `inspection_type` menambah `reference_table`
    - 14 Nov 2026: ketiga field wajib; pelanggaran dirangkum dalam satu pesan 422; versi yang sudah dipakai `review_run` → 409 pada `PUT`. Frontend perlu menambah isian form (lihat PR).
    - Validasi: `team1_lapis_a` hanya untuk `format_completeness`; `reference_table` hanya metode `lookup`; Screening 2 tepat satu item `categorization`; versi yang sudah dipakai review tidak boleh diubah item-nya.
    - _Requirements: 7.3, 7.6, 7.8, 7.9_
    - 20 Nov 2026: item buatan ROCAN hanya `llm`/`llm_rag` dan selalu diperiksa aplikasi. `rule`/`lookup` hanya untuk **item bawaan Tim 1** (tabel `checklist_builtin_items`, migration `0005`), yang disalin ke versi baru dan hanya bisa diaktifkan/dinonaktifkan ROCAN. `manual` dihapus (menjawab keputusan tim A).
  - [ ] 11.6 Input checklist klien (sheet `Screening satu` Bagian I–IV dan `Screening 2 baru`)
    - **Data task** oleh ROCAN/Tim 2. Item Lapis A dan tabel acuan Tim 1 diimpor dengan `scripts/import_checklist_builtin_items.py`; item lainnya diisi ROCAN di form (AI atau AI + dokumen acuan).
    - 20 Nov 2026: `scripts/import_checklist_xlsx.py` mengimpor workbook klien langsung. Bagian I/III sementara diperiksa AI sampai daftar Lapis A Tim 1 ada (OQ-04).
    - 21 Nov 2026: diganti `scripts/import_checklist.py`; isi workbook tertulis langsung di skrip (izin menyimpannya di repo sudah ada), tidak lagi membaca `.xlsx`. Kriteria dan deskripsi K1–K4 ikut mengisi halaman Kategori.
    - **Blocked** sebagian oleh OQ-04 (daftar `item_code` Lapis A).
    - _Requirements: 7.3, 10.2_

- [ ] 12. Migrasi API ke `/api/v1`
  - [x] 12.1 Pindahkan seluruh router ke prefix `/api/v1`; dokumentasi di `/api/v1/docs`, `/api/v1/openapi.json`, `/api/v1/redoc`; pertahankan alias `/health`
    - Prefix di `settings.API_V1_PREFIX`; router dikumpulkan di `app/api/router.py`; dokumentasi memakai Swagger UI/ReDoc bawaan FastAPI (katalog manual `/docs/data` dihapus).
    - _Requirements: 20.1_
  - [~] 12.2 Perbarui tes backend dan `src/api/client.ts` frontend ke prefix baru
    - Tes backend selesai (`tests/paths.py`). **Frontend belum**: masih memanggil `/api/...` (dikerjakan di akhir).
    - _Requirements: 20.1_
  - [x]* 12.3 `GET /api/v1/health/ready` (contract §3.12)
    - `app/api/health.py`; cek paralel dengan batas waktu, detail error hanya di log.
  - [x] 12.4 Perbarui `docs/api/runtime-status.md` setelah tes lulus
    - _Requirements: 20.5_

- [ ] 13. Dokumen Acuan dan Ingestion Data Acuan (Docling)
  - [~] 13.1 Embedding service `intfloat/multilingual-e5-small` (`app/services/embedding.py` ada; verifikasi prefix `query: `/`passage: `)
    - Model final **Blocked** OQ-02.
    - _Requirements: 6.2, 15.6_
  - [~] 13.2 Klien HTTP Docling (`app/services/ingestion_data_acuan/docling.py`; rename dari `ingestion/`; cocokkan dengan panduan)
    - `POST /v1/chunk/hierarchical/file` + varian async, polling 2–5 detik, `do_ocr`/`ocr_lang=id` untuk dokumen hasil pindai; jangan pakai `chunk/hybrid/*`; chunk kosong → gagal. Verifikasi schema respons terhadap `https://dts-lab.web.id/docling/docs`.
    - _Requirements: 15.1–15.5, 15.7_
  - [ ] 13.3 Model `DOC_ACUAN` v2 (metadata jenis/nomor/tahun/keberlakuan, `sha256` unik) + migration
    - _Requirements: 6.1, 6.7_
  - [ ] 13.4 Qdrant collection dan retriever dengan payload provenance dan filter status/jenis/tahun
    - _Requirements: 6.2, 6.6, 11.1_
  - [ ] 13.5 Celery ingestion task (status pada `DOC_ACUAN`, bukan `TASK_PROGRESS`); reingest mengganti chunk setelah berhasil
    - _Requirements: 6.2, 6.4, 6.8, 9.3_
  - [ ] 13.6 API `/api/v1/reference-documents` (contract §3.8)
    - _Requirements: 6.1, 6.3, 6.5, 6.6, 6.7, 6.8_
  - [ ]* 13.7 Property test Property 6 (aktif dapat diambil, nonaktif tidak)
  - [ ] 13.8 Halaman ManageReferenceDocsPage
    - _Requirements: 6.3, 6.5, 6.6_
  - [ ] 13.9 Ingest korpus `dokumen-pendukung` (PDF/XLSX)
    - **Data task**; catat dokumen gagal (mis. XLSX tidak didukung, OQ-12) dan duplikasi versi ringkas/penuh (PRD §16).
    - _Requirements: 6.1, 15.8_

- [~] 14. Checkpoint — Data Master dan Korpus
  - Tes tahap 5–13 lulus; dataset Master RO dan korpus dokumen acuan aktif.

- [ ] 15. Integrasi Modul Ingestion TOR/RAB Tim 1 (in-repo) dan Fallback Docling
  - [ ] 15.1 Validator kontrak ekstraksi dan Lapis A (`app/services/extraction/validation.py`)
    - Muat `docs/api/schemas/team1-extraction.schema.json` dan `team1-format-check.schema.json`; tambah dependensi `jsonschema` (dipin); aturan tambahan contract §4.3 (versi mayor, jenis dokumen, hash, `TIDAK_DIKENALI`). Ekspor `validate_extraction(obj, kind)`.
    - _Requirements: 16.3, 16.4_
  - [ ] 15.2 Paket `app/services/ingestion_tor_rab/` (KODE TIM 1) dengan antarmuka kontrak
    - Buat paket + `__init__.py` yang mengekspor `extract(tor_path, rab_path) -> dict` dan `index(review_request_id, extracted) -> dict`. Sediakan stub + README kontrak; implementasi nyata oleh Tim 1. Tambah dependensi Tim 1 ke `requirements.txt`.
    - **Blocked** untuk implementasi nyata: OQ-03 (interface final & dependensi Tim 1).
    - _Requirements: 16.1, 16.9, 16.10_
  - [ ] ~~15.3 `index()`: chunk + embed + upsert ke Qdrant collection `tor_rab`~~ Dibatalkan (PRD K-27)
    - Collection `tor_rab` terpisah dari `doc_acuan`; payload `review_request_id`/`source`/`page`/`block_id`/`chunk_index`; point id deterministik (idempoten). Config `QDRANT_TORRAB_COLLECTION_NAME`.
    - Pemanfaatan chunk TOR sebagai query retrieval **masih wacana** (OQ) — belum diimplementasi di T5.
    - _Requirements: 16.2_
  - [ ] 15.4 Fallback Docling internal modul (`extract()` fallback → bentuk `team1-extraction`)
    - **Milik modul Tim 1**: konversi Docling ke halaman/blok/tabel; bagian yang tidak tersedia dicatat di `peringatan[]`. Backend tidak memilih jalur.
    - _Requirements: 16.5, 16.7_
  - [ ]* 15.5 Property tests: Property 15 (gerbang kontrak) dan Property 16 (kegagalan ekstraksi & gerbang ROCAN), memakai modul `ingestion_tor_rab` tiruan.
  - [ ] 15.6 Uji kontrak nyata dengan modul Tim 1 aktual (manual)
    - **Blocked** OQ-03, OQ-04.

- [ ] 16. Tabel Acuan BAS/SBM
  - [ ] 16.1 Model `REFERENCE_TABLE`, `REFERENCE_TABLE_ROW`, ekstraksi kandidat + migration
    - _Requirements: 17.2, 17.3_
  - [ ] 16.2 Ekstraksi kandidat tabel via Docling dan unduh CSV
    - _Requirements: 17.1_
  - [ ] 16.3 API impor, validasi, aktivasi (contract §3.9)
    - _Requirements: 17.2, 17.3_
  - [ ] 16.4 Service lookup dan kalkulasi deterministik (BAS, SBM, KRO via Master RO, rasio)
    - Rasio 30% **Blocked** OQ-10 → item diberi `Terjadi Kesalahan pada proses` sampai ditetapkan.
    - _Requirements: 17.4–17.8_
  - [ ]* 16.5 Property test Property 17 (deterministik, tanpa LLM)
  - [ ] 16.6 Halaman ManageReferenceTablesPage
  - [ ] 16.7 Siapkan tabel BAS (Kepdirjen 331) dan SBM 2026/2027 terverifikasi
    - **Data task** oleh Tim 2; diverifikasi manusia sebelum diaktifkan.
    - _Requirements: 17.2_

- [ ] 17. Pipeline Review
  - [ ] 17.1 Model `REVIEW_RUN`, `PIPELINE_STAGE`, `EXTRACTION_RESULT` + migration; `HASIL_REVIEW` v2 (revision, decision, final_category)
    - _Requirements: 4.4, 4.10_
  - [x] 17.2 Pemicuan review OTOMATIS saat submit/resubmit (enqueue `review_task`; tanpa `start-review`)
    - Submit/resubmit berhasil → buat REVIEW_RUN + enqueue; tanpa checklist aktif → tetap `menunggu_review`.
    - `POST /review-requests/{id}/retry-review` (ROCAN, hanya dari `gagal`).
    - _Requirements: 4.1, 4.2, 4.3, 4.11_
  - [ ]* 17.3 Property test Property 14 (pemicuan otomatis & idempoten)
  - [~] 17.4 Orchestrator T1–T8 dengan pencatatan tahap dan isolasi kegagalan per item
    - Kerangka selesai (`services/review_orchestrator.py`); tahap penilaian menunggu modul tim AI. Validasi keluaran `extract()` terhadap JSON schema (kontrak §4.2 langkah 2) belum.
    - 18 Nov 2026: run yang terhenti karena worker mati (OOM, restart saat deploy) dijadikan `gagal` agar bisa `retry-review` (`fail_interrupted_runs`, sinyal `task_failure`/`worker_ready`).
    - _Requirements: 4.4, 4.7, 4.8, 4.9_
  - [x] 17.5 `GET /review-requests/{id}/progress` (polling)
    - _Requirements: 4.5, 4.6_
  - [ ] 17.6 Tahap `format_check`: pemetaan Lapis A → item checklist
    - _Requirements: 10.1–10.6_
  - [ ] 17.7 Tahap `sectioning`
  - [ ] 17.8 `LLMClient` dapat diganti
    - **Blocked** OQ-01 (provider dan kebijakan data); implementasi tiruan untuk tes.
  - [ ] 17.9 Tahap `retrieval` + `substance_assessment` dengan validasi schema dan kutipan
    - _Requirements: 11.1–11.6_
  - [ ] 17.10 Tahap `categorization` (Screening 2 vs klaim Satker)
    - _Requirements: 12.1–12.4_
  - [x] 17.11 Tahap `aggregation`; simpan Hasil_AI dan salinan awal Hasil_Final
    - _Requirements: 4.9, 9.6_
  - [ ]* 17.12 Property test Property 2 (satu hasil per item)
  - [ ] 17.13 Komponen ReviewProgress (polling)
    - _Requirements: 4.5_

- [x] 18. Verifikasi dan Finalisasi
  - [x] 18.1 `GET /result`, `PATCH /result/final` (expected_revision, alasan wajib), `GET /result/history`
    - `api/results.py`, `services/result_service.py`; baris pengajuan dikunci saat menulis.
    - _Requirements: 5.1–5.5, 5.8_
  - [x] 18.2 `POST /finalize`: keputusan + kategori final
    - Notifikasi dihapus dari scope; sampel kurasi menyusul di task 19.1. `note` dicatat di riwayat.
    - _Requirements: 5.6, 5.7, 9.2, 12.5_
  - [~]* 18.3 Property test Property 1 (Hasil_AI immutable) dan unit test finalisasi
    - Unit test finalisasi dan pemeriksaan `hasil_ai` tidak berubah ada di `tests/test_results_api.py`; property test (Hypothesis) belum.

- [ ] 19. Kurasi Data SFT (DIKELUARKAN dari MVP, PRD K-31; jangan dikerjakan)
  - [ ] 19.1 Pembuatan `CURATION_SAMPLE` saat finalisasi
    - Tambahkan index `curation_samples.hasil_review_id` (FK `ON DELETE CASCADE`) lewat migration baru, sekaligus `index=True` di model. Index ini belum ada di migration 0001.
    - _Requirements: 18.1_
  - [ ] 19.2 API sampel dan ekspor JSONL + manifest, penyamaran data pribadi
    - _Requirements: 18.2, 18.3_
  - [ ] 19.3 Halaman CurationPage

- [ ] 20. Frontend: Detail, Dashboard, dan Routing
  - [ ] 20.1 ChecklistReviewEditor (tiga status resmi, bukti per item, perbedaan AI vs final)
    - _Requirements: 5.1, 5.4, 14.1_
  - [ ] 20.2 ReviewRequestDetailPage (Satker: hasil final + resubmit; ROCAN: berdampingan, progres, finalisasi)
    - _Requirements: 5.1, 5.6, 13.3, 13.5_
  - [ ] 20.3 DashboardPage adaptif per peran + RoleGuard
    - _Requirements: 2.6, 3.4, 13.1, 13.2_
  - [ ] 20.4 ReviewRequestListPage ROCAN dengan filter tahun/hierarki/kategori/status/tanggal
    - _Requirements: 13.2_
  - [ ] 20.5 LoginPage, `useAuth`, routing berbasis peran
    - _Requirements: 1.1–1.5_

- [ ] 21. Golden Set dan Evaluasi
  - [ ] 21.1 Format label dan skrip evaluasi offline
    - _Requirements: 19.3_
  - [ ] 21.2 Pelabelan 6 pasangan TOR/RAB oleh Tim 2, verifikasi ROCAN/klien
    - **Data task**; target metrik **Blocked** OQ-14.
    - _Requirements: 19.1, 19.2_

- [ ] 22. Integration Tests
  - [ ]* 22.1 Ingestion end-to-end (Docling tiruan → Qdrant uji → retrieval)
  - [ ]* 22.2 Review end-to-end otomatis dengan modul `ingestion_tor_rab` tiruan: submit → review otomatis → gerbang ROCAN → finalize; plus kasus `gagal` + `retry-review`
  - [x] ~~22.3 Email dengan SMTP mock~~ (dihapus bersama notifikasi)
  - [ ]* 22.4 Frontend property tests (FileUploader, ChecklistReviewEditor, CascadingHierarchySelect)

- [~] 23. Kesiapan Deploy
  - [x] 23.1 Perbaiki publikasi port, worker `Exited (137)` (memori), dan migrasi saat startup
    - 14 Nov 2026: `docker-compose.prod.yml`: hanya Caddy (80/443, HTTPS otomatis, `deploy/Caddyfile`) yang membuka port; layanan `migrate` sekali jalan sebelum `api`; batas memori worker dan `--max-memory-per-child`; rotasi log; Swagger mati (`ENABLE_API_DOCS=false`). Panduan: `docs/deploy.md`. Belum diuji di VPS sungguhan.
  - [~] 23.2 Lint backend/frontend bersih
    - Backend bersih (`ruff check`), dijaga `tests/test_lint.py`; import `TYPE_CHECKING` untuk nama relasi model. Frontend dikelola tim frontend.
  - [x] 23.3 Konfigurasi secret (JWT, kredensial database/Redis, API key LLM) di luar repo; modul Tim 1 in-repo tidak lagi memakai token/secret callback HTTP
    - `.env` hanya di server (lihat `docs/deploy.md`); `.env.example` memuat cara membuat nilai acak; nama kunci JWT yang salah (`ACCESS_TOKEN_EXPIRE_MINUTES`, `REFRESH_TOKEN_EXPIRE_DAYS`) dan `MAX_FILE_SIZE_MB=50` di `.env.example` diperbaiki. Modul Tim 1 sudah in-repo.

- [~] 24. Final Checkpoint — semua tes lulus dan acceptance criteria PRD §18 terpenuhi

## Notes

- Model embedding e5 wajib memakai prefix `passage: ` saat ingestion dan `query: ` saat retrieval.
- Docling dipakai sebagai HTTP API eksternal `https://dts-lab.web.id/docling`; gunakan `chunk/hierarchical/*`, bukan `chunk/hybrid/*`.
- Modul Tim 1 (`app/services/ingestion_tor_rab/`): kode in-repo, backend panggil `extract()`/`index()` langsung (bukan HTTP). Interface & kontrak data: `docs/api/contract.md` §4; Docling: §5.
- Collection Qdrant: hanya dokumen acuan. TOR/RAB tidak disimpan di Qdrant (PRD K-27).
- Pesan error dalam Bahasa Indonesia.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["12.1", "12.2", "3.5", "6.3"] },
    { "id": 1, "tasks": ["6.4", "11.5", "12.4", "13.3", "15.1", "17.1"] },
    { "id": 2, "tasks": ["6.5", "6.6", "13.2", "13.4", "15.2", "16.1"] },
    { "id": 3, "tasks": ["5.4", "6.7", "8.6", "13.5", "15.3", "16.2", "17.2"] },
    { "id": 4, "tasks": ["5.5", "6.8", "8.7", "8.8", "9.6", "13.6", "15.4", "16.3", "17.4"] },
    { "id": 5, "tasks": ["8.9", "6.9", "11.3", "11.6", "13.8", "13.9", "15.5", "16.4", "17.5", "17.6"] },
    { "id": 6, "tasks": ["16.6", "16.7", "17.7", "17.8", "17.13"] },
    { "id": 7, "tasks": ["17.9", "17.10"] },
    { "id": 8, "tasks": ["17.11", "17.12"] },
    { "id": 9, "tasks": ["18.1", "18.2"] },
    { "id": 10, "tasks": ["18.3", "19.1", "20.1", "20.5"] },
    { "id": 11, "tasks": ["19.2", "20.2", "20.3", "20.4"] },
    { "id": 12, "tasks": ["19.3", "21.1", "22.1", "22.2", "22.3", "22.4"] },
    { "id": 13, "tasks": ["21.2", "23.1", "23.2", "23.3"] }
  ]
}
```
