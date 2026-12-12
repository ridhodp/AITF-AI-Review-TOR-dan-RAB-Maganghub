# Design Document

## Overview

Sistem Review TOR dan RAB adalah aplikasi web modular monolith: satu backend FastAPI dengan worker Celery, frontend React + TypeScript, PostgreSQL, Redis, dan Qdrant. Ekstraksi TOR/RAB + Lapis A disediakan sebagai **modul in-repo milik Tim 1** (`app.services.ingestion_tor_rab`) yang dipanggil langsung oleh worker. Dua dependensi eksternal tersisa: **Docling kampus** (ingestion dokumen acuan, ekstraksi tabel acuan, dan fallback ekstraksi TOR/RAB internal modul Tim 1), serta **provider LLM** (belum diputuskan, PRD OQ-01).

Acuan: `docs/prd.md` (PRD v2), kontrak API `docs/api/contract.md`, schema kontrak Tim 1 di `docs/api/schemas/`. Penanda `[PRD …]` merujuk PRD.

### Tujuan Desain

- Memisahkan tanggung jawab: aplikasi memiliki pengajuan, orkestrasi, penilaian, verifikasi, dan audit; Tim 1 memiliki ekstraksi TOR/RAB dan Lapis A.
- Satu bentuk data ekstraksi (`team1-extraction.schema.json`) untuk jalur utama dan fallback, sehingga tahap setelah ekstraksi tidak bergantung pada jalur.
- Pemeriksaan deterministik (BAS/SBM/KRO, angka) memakai kode program, bukan LLM.
- Setiap temuan dapat ditelusuri ke dokumen, halaman, dan kutipan; Hasil_AI immutable, Hasil_Final teraudit.
- Kegagalan sebagian tidak menggugurkan seluruh review: item terdampak diberi `Terjadi Kesalahan pada proses`.

### Keputusan Desain Utama

| Keputusan | Pilihan | Sumber/alasan |
|---|---|---|
| Arsitektur | Modular monolith (API + worker) | Tim kecil; satu deploy; batas modul jelas |
| Backend | FastAPI (Python) | Runtime yang sudah ada |
| Frontend | React + TypeScript | Runtime yang sudah ada |
| Database | PostgreSQL (JSONB untuk hasil) | Audit trail dan transaksi |
| Vector DB | Qdrant | Filter payload (status/jenis/tahun dokumen) |
| Task queue | Celery + Redis | Pipeline panjang di luar request HTTP |
| Ekstraksi TOR/RAB | Modul `ingestion_tor_rab` Tim 1 (in-repo); fallback Docling internal modul | PRD K-13, K-17 |
| Ingestion dokumen acuan | Docling kampus `POST /v1/chunk/hierarchical/file` | PRD K-02, K-03 |
| Embedding | Default runtime `intfloat/multilingual-e5-small` (384 dimensi; prefix `query: ` / `passage: `) | Sudah ada di `app/core/config.py`; **final menunggu PRD OQ-02** |
| LLM | Lewat antarmuka `LLMClient` yang dapat diganti | Provider dan kebijakan data menunggu PRD OQ-01 |
| Progres | Polling `GET /review-requests/{id}/progress` | PRD K-18; menggantikan rancangan SSE lama |
| Email | SMTP | PRD K-10; provider PRD OQ-09 |
| Autentikasi | JWT access + refresh (rotasi, revoke via Redis) | Runtime yang sudah ada |
| API | Prefix `/api/v1` | PRD K-22 |

---

## Architecture

```mermaid
graph TB
    subgraph Client["Browser (React SPA)"]
        UI[Frontend]
    end

    subgraph App["Aplikasi Tim 2 (+ modul Tim 1 in-repo)"]
        API[FastAPI /api/v1\nAuth · RBAC · validasi]
        WORKER[Celery worker\npipeline review · ingestion · impor · email · ekspor]
        T1[Modul ingestion_tor_rab Tim 1\nextract\nin-process]
        PG[(PostgreSQL)]
        REDIS[(Redis)]
        QD[(Qdrant)]
        FS[File storage\nprivat]
    end

    subgraph External["Layanan eksternal"]
        DOC[Docling kampus\ndts-lab.web.id/docling]
        LLM[Provider LLM\nOQ-01]
        SMTP[SMTP]
    end

    UI -->|HTTPS + JWT| API
    API --> PG
    API --> FS
    API -->|enqueue| REDIS
    REDIS --> WORKER
    WORKER --> PG
    WORKER --> FS
    WORKER --> QD
    WORKER -->|import + panggil extract| T1
    T1 -.->|fallback internal| DOC
    WORKER -->|ingestion acuan · tabel acuan| DOC
    WORKER --> LLM
    WORKER --> SMTP
```

### Alur Data Utama

**Pengajuan (Satker):**

```text
Pilih Tahun → Program → Kegiatan → KRO → RO (difilter unit akun)
→ isi judul, deskripsi, kategori usulan K1–K4 → unggah TOR PDF + RAB PDF
→ API validasi baris Master RO (dataset aktif, tanpa issue, unit cocok) dan PDF
→ simpan berkas privat + snapshot hierarki/unit/prioritas → status menunggu_review
→ **enqueue review_task otomatis** (bila ada checklist aktif) → dalam_proses
```

**Pipeline review (otomatis setelah submit/resubmit):**

```text
submit/resubmit berhasil → enqueue review_task → status dalam_proses
                          → buat REVIEW_RUN + 8 PIPELINE_STAGE (menunggu)
T1 extraction     : extracted = ingestion_tor_rab.extract(tor_path, rab_path)
                    → validasi extracted.tor/.rab thd team1-extraction.schema.json
                    → (pemilihan jalur utama vs fallback Docling internal modul Tim 1)
T2 format_check   : ambil extracted.format_check → validasi → petakan item_code → display_code
                    (format_check null/fallback: dilewati; item team1_lapis_a = Terjadi Kesalahan pada proses)
T3 sectioning     : petakan blok TOR ke section checklist (bagian panjang dipotong, tanpa embedding; PRD K-27); tabel RAB ke komponen biaya
T4 reference_table_check : lookup BAS/SBM/KRO + perhitungan (deterministik)
T5 retrieval      : potongan bagian TOR sebagai query → chunk dokumen acuan aktif dari Qdrant (filter jenis/tahun/status)
T6 substance_assessment : LLM per item dengan rubrik + validasi schema dan kutipan
T7 categorization : rekomendasi K1–K4 vs klaim Satker
T8 aggregation    : susun Hasil_AI (immutable) + salinan awal Hasil_Final
→ status siap_diverifikasi → notifikasi ROCAN
```

**Verifikasi dan finalisasi:**

```text
ROCAN buka hasil → edit item (expected_revision, alasan wajib bila status berubah)
→ finalize (decision + final_category) → status selesai_revisi | selesai_disetujui
→ notifikasi in-app + email Satker → buat CURATION_SAMPLE per item
```

**Ingestion dokumen acuan:**

```text
ROCAN unggah PDF/XLSX + metadata → cek checksum (duplikat → 409)
→ worker: Docling chunk/hierarchical (async untuk dokumen besar, polling 2–5 detik)
→ validasi chunk ≠ 0 → embedding → upsert Qdrant (payload provenance) → status active
```

**Tabel acuan BAS/SBM:**

```text
ROCAN unggah PDF sumber → Docling convert (tabel) → kandidat CSV diunduh
→ diverifikasi manusia → impor CSV terverifikasi (versi draft + laporan validasi)
→ aktivasi (satu aktif per jenis+tahun)
```

---

## Components and Interfaces

### Backend Module Structure (target)

```text
app/
├── api/                         # router /api/v1
│   ├── auth.py                  # login, refresh, logout, me
│   ├── users.py                 # Super Admin; unit Eselon untuk Satker
│   ├── master_data.py           # fiscal-years, units, programs, activities, kros, ros, datasets
│   ├── review_requests.py       # pengajuan, dokumen, versi, resubmisi (submit → enqueue review_task otomatis)
│   ├── review_pipeline.py       # retry-review (ROCAN, hanya dari `gagal`), progress
│   ├── review_results.py        # result, result/final, history, finalize
│   ├── checklists.py
│   ├── reference_documents.py
│   ├── reference_tables.py
│   ├── curation.py
│   ├── notifications.py
│   └── health.py
├── core/                        # config, security, rbac
├── models/                      # SQLAlchemy
├── schemas/                     # Pydantic (kontrak API)
├── services/
│   ├── master_data/             # parser RENJA, validasi issue, query cascading
│   ├── ingestion_tor_rab/       # KODE TIM 1 (in-repo). Ekspor: extract(tor,rab)->dict, index(rr_id,extracted)->upsert `tor_rab`.
│   │                            #   Ekstraksi + chunk + embed + upsert; fallback Docling internal modul.
│   ├── ingestion_data_acuan/    # (eks `ingestion/`) dokumen acuan → chunk → embedding → Qdrant `doc_acuan`
│   │   ├── docling.py           # klien HTTP Docling (convert, chunk, async, poll)
│   │   └── pipeline.py          # normalisasi chunk → embed → upsert
│   ├── extraction/validation.py # JSON Schema + aturan kontrak team1-extraction (dipakai orchestrator)
│   ├── reference_tables/        # ekstraksi kandidat, impor, lookup, kalkulasi
│   ├── review/
│   │   ├── orchestrator.py      # menjalankan tahap T1–T8, mencatat PIPELINE_STAGE
│   │   ├── format.py            # review format: pemetaan Lapis A → item checklist
│   │   ├── sectioning.py
│   │   ├── retrieval.py
│   │   ├── substansi.py         # review substansi: LLM + validasi kutipan
│   │   ├── kategorisasi.py      # Screening 2 (K1–K4)
│   │   └── aggregation.py
│   ├── llm/client.py            # LLMClient (provider OQ-01)
│   ├── embedding.py
│   ├── curation.py              # sampel + ekspor JSONL
│   ├── notification.py
│   └── file_storage.py
└── tasks/                       # Celery: review_task, ingestion_task, dataset_import_task,
                                 #         table_extraction_task, curation_export_task, notification_task
```

### Antarmuka utama

```python
# Modul Tim 1 in-repo (app.services.ingestion_tor_rab) — kontrak antar-tim
def extract(tor_path: str, rab_path: str) -> dict: ...
    # -> {"schema_version","tor","rab","format_check"|None,"lapis_a_ruleset_version"|None,"warnings"[]}
    #    tor/rab valid thd team1-extraction.schema.json; melempar exception bila gagal total.
    #    Pemilihan jalur utama vs fallback Docling adalah urusan internal modul.

# index() tidak dipanggil (PRD K-27): tidak ada retrieval TOR/RAB.

# Dipakai orchestrator (milik Tim 2):
def validate_extraction(obj: dict, kind: Literal["tor","rab"]) -> list[StageError]: ...
    # JSON Schema + versi mayor + jenis dokumen + hash; pesan aman per dokumen.

class LLMClient(Protocol):
    model_id: str
    def assess(self, prompt: AssessmentPrompt) -> dict: ...   # JSON; divalidasi pemanggil

class ReviewOrchestrator:
    def run(self, run_id: UUID) -> None: ...   # T1..T8; idempoten per tahap
```

Pembagian tanggung jawab jalur ekstraksi (PRD K-17, OQ-05):

1. Orchestrator (Tim 2) memanggil `extract()`; tidak memilih jalur ekstraksi.
2. Pemilihan jalur utama vs fallback Docling (termasuk retry/timeout internal) adalah tanggung jawab modul `ingestion_tor_rab` Tim 1.
3. Orchestrator memvalidasi keluaran `extract()` dengan `validate_extraction()`; keluaran tidak valid atau versi mayor tidak cocok → item dokumen tersebut `Terjadi Kesalahan pada proses`.
4. `extract()` melempar exception atau kedua dokumen gagal → Run_Review `gagal`, notifikasi ROCAN.
5. Dokumen `TIDAK_DIKENALI`/gagal karena isi → item terkait `Terjadi Kesalahan pada proses` (bukan error sistem).

### Frontend (target)

```text
src/pages/
  LoginPage · DashboardPage
  SubmitRequestPage          # dropdown cascading + kategori + 2 PDF
  ReviewRequestListPage      # Satker: milik sendiri; ROCAN: semua + filter
  ReviewRequestDetailPage    # progres (polling) · hasil · verifikasi · finalisasi
  ManageUsersPage            # unit Eselon I/II untuk Satker
  ManageMasterDataPage       # impor dataset RENJA, laporan issue, aktivasi
  ManageChecklistPage        # metode + pelaksana per item
  ManageReferenceDocsPage
  ManageReferenceTablesPage
  CurationPage
src/components/
  CascadingHierarchySelect · ReviewProgress (polling) · ChecklistReviewEditor
  EvidenceViewer · NotificationBell · FileUploader · RoleGuard
```

---

## Data Models

```mermaid
erDiagram
    USER {
        uuid id PK
        varchar nip UK
        varchar nama
        varchar email
        enum role "super_admin|rocan|satker"
        varchar unit_eselon1_code "wajib bila satker"
        varchar unit_eselon1_name
        varchar unit_eselon2_code "wajib bila satker"
        varchar unit_eselon2_name
        boolean is_active
    }
    MASTER_RO_DATASET {
        uuid id PK
        int fiscal_year
        varchar source_filename
        varchar source_sha256
        enum status "draft|active|superseded"
        int row_count
        int valid_row_count
        uuid imported_by FK
        timestamp activated_at
    }
    MASTER_RO_ROW {
        uuid id PK
        uuid dataset_id FK
        int row_number
        varchar program_code
        varchar program_name
        varchar activity_code
        varchar activity_name
        varchar kro_code
        varchar kro_name
        varchar ro_code
        varchar ro_name
        varchar unit_eselon1_code
        varchar unit_eselon1_name
        varchar unit_eselon2_code
        varchar unit_eselon2_name
        varchar priority
        jsonb raw
        boolean has_issue
    }
    MASTER_RO_ISSUE {
        uuid id PK
        uuid dataset_id FK
        int row_number
        enum issue "missing_value|duplicate_combination|inconsistent_metadata|unparseable_code"
        varchar column
    }
    REVIEW_REQUEST {
        uuid id PK
        uuid owner_id FK
        uuid master_ro_row_id FK
        int fiscal_year
        varchar title
        text description
        enum proposal_category "K1|K2|K3|K4"
        jsonb hierarchy_snapshot "program, activity, kro, ro, unit, priority"
        varchar tor_storage_key
        varchar tor_sha256
        varchar rab_storage_key
        varchar rab_sha256
        enum status "menunggu_review|dalam_proses|siap_diverifikasi|selesai_revisi|selesai_disetujui|gagal"
        int version_number
        uuid parent_request_id FK
        int resubmission_count
    }
    REVIEW_RUN {
        uuid id PK
        uuid review_request_id FK
        uuid checklist_version_id FK
        enum extraction_path "team1|docling_fallback (dilaporkan modul; informatif)"
        varchar team1_job_id "legacy, null pada model in-repo"
        jsonb provenance "schema/ruleset/table versions, llm, embedding, prompt"
        uuid started_by FK "null bila dipicu otomatis; terisi pada retry-review ROCAN"
        timestamp started_at
        timestamp finished_at
    }
    PIPELINE_STAGE {
        uuid id PK
        uuid run_id FK
        enum stage "extraction|format_check|sectioning|reference_table_check|retrieval|substance_assessment|categorization|aggregation"
        enum status "menunggu|berjalan|selesai|gagal|dilewati"
        text message
        timestamp started_at
        timestamp finished_at
    }
    EXTRACTION_RESULT {
        uuid id PK
        uuid run_id FK
        enum kind "tor|rab|format_check"
        varchar schema_version
        jsonb payload
    }
    HASIL_REVIEW {
        uuid id PK
        uuid review_request_id FK
        uuid run_id FK
        jsonb hasil_ai "immutable"
        jsonb hasil_final
        int final_revision
        enum final_category "K1|K2|K3|K4"
        enum decision "selesai_revisi|selesai_disetujui"
        uuid finalized_by FK
        timestamp finalized_at
    }
    HASIL_FINAL_EDIT {
        uuid id PK
        uuid hasil_review_id FK
        int revision
        uuid item_id
        varchar field
        jsonb old_value
        jsonb new_value
        text change_reason
        uuid changed_by FK
    }
    CHECKLIST_VERSION {
        uuid id PK
        varchar nama_versi
        jsonb screening_1_items
        jsonb screening_2_items
        boolean is_active
        uuid created_by FK
    }
    DOC_ACUAN {
        uuid id PK
        varchar title
        varchar doc_type
        varchar number
        int effective_year
        enum validity "berlaku|draf|historis"
        varchar sha256 UK
        enum status "pending|processing|active|failed|inactive"
        int chunks_count
        text error_message
    }
    REFERENCE_TABLE {
        uuid id PK
        enum table_type "bas|sbm"
        int fiscal_year
        uuid source_document_id FK
        enum status "draft|active|superseded"
        int row_count
    }
    REFERENCE_TABLE_ROW {
        uuid id PK
        uuid table_id FK
        jsonb values
        int source_page
    }
    CURATION_SAMPLE {
        uuid id PK
        uuid review_request_id FK
        uuid item_id
        jsonb input_snapshot
        jsonb hasil_ai_item
        jsonb hasil_final_item
        enum status "pending|approved|rejected"
    }
    CURATION_EXPORT {
        uuid id PK
        enum status "pending|processing|succeeded|failed"
        varchar storage_key
        varchar sha256
        int sample_count
    }
    NOTIFICATION {
        uuid id PK
        uuid user_id FK
        varchar jenis
        varchar judul
        text pesan
        uuid related_review_id FK
        boolean is_read
    }

    USER ||--o{ REVIEW_REQUEST : mengajukan
    MASTER_RO_DATASET ||--o{ MASTER_RO_ROW : berisi
    MASTER_RO_DATASET ||--o{ MASTER_RO_ISSUE : melaporkan
    MASTER_RO_ROW ||--o{ REVIEW_REQUEST : dipilih
    REVIEW_REQUEST ||--o{ REVIEW_REQUEST : resubmisi_dari
    REVIEW_REQUEST ||--o{ REVIEW_RUN : dijalankan
    REVIEW_RUN ||--o{ PIPELINE_STAGE : tahap
    REVIEW_RUN ||--o{ EXTRACTION_RESULT : menghasilkan
    REVIEW_RUN ||--o| HASIL_REVIEW : menghasilkan
    HASIL_REVIEW ||--o{ HASIL_FINAL_EDIT : riwayat
    CHECKLIST_VERSION ||--o{ REVIEW_RUN : dipakai
    REFERENCE_TABLE ||--o{ REFERENCE_TABLE_ROW : berisi
    HASIL_REVIEW ||--o{ CURATION_SAMPLE : menjadi
    USER ||--o{ NOTIFICATION : menerima
```

Catatan migrasi:

- `MASTER_RO` lama (kode, deskripsi, status aktif) digantikan `MASTER_RO_DATASET` + `MASTER_RO_ROW`. Kolom `review_requests.master_ro_id` dan `nama_program`/`deskripsi_program` dimigrasi ke `master_ro_row_id`, `title`, `description`.
- `TASK_PROGRESS` lama digantikan `PIPELINE_STAGE` (review) dan kolom status pada `DOC_ACUAN`/`REFERENCE_TABLE`/`CURATION_EXPORT`.
- Storage key bersifat internal; tidak pernah dikembalikan API.

### Bentuk JSONB

`hasil_ai` / `hasil_final` mengikuti `ReviewResultResponse` dan `ResultItem` pada `docs/api/contract.md` §3.6. Item checklist mengikuti `ChecklistItem` §3.7 (menambah `section`, `method`, `executor`; `inspection_type` menambah `reference_table`).

---

## Correctness Properties

*Properti adalah pernyataan yang harus berlaku untuk semua eksekusi valid; diuji dengan property-based test.*

### Property 1: Hasil_AI Immutable
*Untuk setiap* urutan edit ROCAN, field `hasil_ai` tidak berubah; hanya `hasil_final` dan `HASIL_FINAL_EDIT` yang bertambah.
**Validates: Requirements 5.2, 5.3, 5.4**

### Property 2: Setiap Item Checklist Memiliki Tepat Satu Hasil
*Untuk setiap* run yang mencapai `aggregation`, setiap item pada versi checklist run memiliki tepat satu `ResultItem` dengan status valid; tidak ada item di luar versi tersebut. Berlaku juga bila tahap lain gagal atau dilewati.
**Validates: Requirements 4.7, 7.5, 10.3, 14.1**

### Property 3: Validasi Berkas Unggahan
*Untuk setiap* berkas TOR/RAB, hanya PDF valid dalam batas ukuran yang diterima; penolakan tidak menyimpan berkas dan tidak mengubah state.
**Validates: Requirements 3.2, 3.3**

### Property 4: Batas Resubmisi
`resubmission_count` tidak pernah melebihi batas konfigurasi.
**Validates: Requirements 3.7**

### Property 5: Transisi Status Valid
Hanya transisi berikut yang terjadi: `menunggu_review → dalam_proses`; `dalam_proses → siap_diverifikasi | gagal`; `siap_diverifikasi → selesai_revisi | selesai_disetujui`; `selesai_revisi →` versi baru `menunggu_review` (resubmisi).
**Validates: Requirements 3.1, 3.8, 4.1, 4.8, 4.9, 5.6**

### Property 6: Dokumen Acuan Aktif Dapat Diambil, Nonaktif Tidak
*Untuk setiap* dokumen acuan `active`, retrieval dengan filter default dapat mengembalikan chunk-nya; setelah dinonaktifkan, tidak ada chunk dokumen tersebut yang dikembalikan.
**Validates: Requirements 6.2, 6.6**

### Property 7: Notifikasi pada Perubahan Status
Setiap perubahan status Review_Request membuat minimal satu Notifikasi dengan `related_review_id` yang benar.
**Validates: Requirements 3.5, 5.7, 9.1, 9.6**

### Property 8: RBAC
Kombinasi peran–endpoint yang tidak diizinkan menghasilkan 403 tanpa efek samping.
**Validates: Requirements 1.5, 4.3, 7.1**

### Property 9: Satu Checklist Aktif
Setelah aktivasi apa pun, tepat satu versi checklist aktif.
**Validates: Requirements 7.5**

### Property 10: Nomor Versi Monoton
Dalam satu rantai resubmisi, `version_number` selalu bertambah.
**Validates: Requirements 3.8, 13.4**

### Property 11: Isolasi Kepemilikan Satker
*Untuk setiap* pasangan Satker A ≠ B, A tidak dapat membaca, mengunduh, melihat progres, atau melakukan resubmisi Review_Request milik B (404).
**Validates: Requirements 4.5, 13.1, 13.6**

### Property 12: Validasi Hierarki Pengajuan
*Untuk setiap* pengajuan, sistem menerima `master_ro_row_id` hanya jika baris berada di dataset aktif tahun tersebut, tidak memiliki issue, dan unit Eselon II-nya sama dengan unit akun; snapshot yang disimpan sama dengan nilai baris.
**Validates: Requirements 3.9, 3.10, 3.11, 8.7**

### Property 13: Satu Dataset Aktif per Tahun
Setelah aktivasi dataset Master RO apa pun, tepat satu dataset `active` per `fiscal_year`; dataset tahun lain tidak berubah.
**Validates: Requirements 8.5**

### Property 14: Pemicuan Review Otomatis & Idempoten
*Untuk setiap* submit/resubmit yang berhasil dengan checklist aktif, tepat satu REVIEW_RUN dibuat dan `review_task` dienqueue otomatis; pemicuan ulang (`retry-review`) hanya sah dari status `gagal` dan tidak membuat REVIEW_RUN aktif ganda per Review_Request.
**Validates: Requirements 4.1, 4.11**

### Property 15: Gerbang Kontrak Ekstraksi
*Untuk setiap* keluaran `extract()`, tahap setelah `extraction` hanya menerima JSON yang valid terhadap schema dengan versi mayor yang didukung; selain itu item dokumen tersebut `Terjadi Kesalahan pada proses`.
**Validates: Requirements 16.3, 16.5**

### Property 16: Kegagalan Ekstraksi & Gerbang ROCAN
*Untuk setiap* keluaran modul `ingestion_tor_rab` (sukses, sebagian, exception, `format_check=None`): bila kedua dokumen gagal atau `extract()` melempar exception → Run_Review `gagal` + notifikasi ROCAN; bila `format_check` tidak tersedia → tahap `format_check` `dilewati` dan semua item `team1_lapis_a` `Terjadi Kesalahan pada proses`. Hasil_AI tidak pernah sampai ke Satker sebelum ROCAN finalize.
**Validates: Requirements 4.8, 10.4, 16.6, 16.8**

### Property 17: Pemeriksaan Tabel Acuan Deterministik
Untuk input RAB dan versi tabel yang sama, hasil item `reference_table` selalu identik dan tidak memanggil LLM.
**Validates: Requirements 17.4**

---

## Error Handling

| Kategori | Contoh | Strategi |
|---|---|---|
| Validasi input | Bukan PDF, baris Master RO tidak valid | 422/413, pesan Bahasa Indonesia |
| Autentikasi | Token kedaluwarsa | 401 generik |
| Otorisasi | Peran tidak berhak | 403; akses objek milik Satker lain → 404 |
| Konflik | Duplikasi NIP/checksum, status tidak sesuai, revisi usang | 409 |
| Dependensi tidak tersedia | Redis/storage | 503 |
| Ekstraksi Tim 1 gagal (jalur utama) | `extract()` exception/jalur utama gagal | Fallback Docling internal modul Tim 1 (di luar kendali backend) |
| Keluaran `extract()` tidak valid | Schema gagal | Catat, item dokumen tersebut `Terjadi Kesalahan pada proses` |
| Docling lambat | Dokumen besar (ingestion acuan / fallback internal) | Async + polling 2–5 detik; timeout aplikasi ≠ gagal job |
| LLM gagal/keluaran tidak valid | Timeout, JSON salah, kutipan tidak ditemukan | Retry terbatas → item `Terjadi Kesalahan pada proses` |
| Kegagalan total | Ekstraksi kedua dokumen gagal di semua jalur | Status `gagal`, notifikasi ROCAN |
| Server error | Bug | 500 generik; detail hanya di log |

Pesan error di API dan `PIPELINE_STAGE.message` tidak memuat stack trace, path storage, token, atau isi dokumen.

---

## Testing Strategy

### Property-Based Testing

Library: **Hypothesis** (backend), **fast-check** (frontend). Minimal 100 iterasi per properti. Tag:

```python
# Feature: tor-rab-review-system, Property {n}: {judul}
```

Properti 1–17 di atas diuji; tes Property 6 memakai Qdrant tiruan/in-memory atau Qdrant uji.

### Unit Testing

Framework: **pytest** (backend), **Vitest** (frontend). Fokus:

- Parser RENJA (pemisahan kode/label, nol di depan, laporan issue) dengan fixture dari CSV RENJA 2026.
- Validasi JSON ekstraksi terhadap `docs/api/schemas/team1-extraction.schema.json` (contoh valid dan tidak valid).
- Pemetaan Lapis A → item checklist, termasuk item yang hilang.
- Modul `ingestion_tor_rab` Tim 1 dengan implementasi tiruan (`extract`): keluaran valid, sebagian, exception, `format_check=None`.
- Klien Docling (sinkron/async, polling, chunk kosong) dengan server tiruan.
- Lookup/kalkulasi tabel acuan.
- Validasi keluaran LLM dan pengecekan keberadaan kutipan.
- Komponen frontend: dropdown cascading, progres polling, editor verifikasi.

### Integration Testing

- Alur end-to-end dengan modul Tim 1 tiruan: submit → review otomatis → progres → Hasil_AI → (gerbang ROCAN) edit → finalize → notifikasi + email (SMTP mock) → sampel kurasi.
- Alur yang sama saat jalur ekstraksi utama gagal (fallback Docling internal modul) dan saat `extract()` gagal total (Run_Review `gagal` → notifikasi + `retry-review` ROCAN).
- Ingestion dokumen acuan → Qdrant uji → retrieval.
- Uji kontrak nyata terhadap modul Tim 1 aktual dan Docling kampus dijalankan manual (bukan bagian CI) karena bergantung kode/layanan eksternal.

### Evaluasi Mutu

Skrip offline golden set (Requirement 19) melaporkan metrik per tahap; tidak dijalankan di CI.
