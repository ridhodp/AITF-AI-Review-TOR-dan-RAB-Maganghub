# API Contract MVP — Sistem Ulasan TOR dan RAB

> **SUPERSEDED (27 Oktober 2026)** — Digantikan oleh `docs/api/contract.md` (v2.0). Disimpan sebagai arsip; jangan dijadikan acuan.

Status: DRAFT v1.1 — keputusan route dan role-flow diperbarui berdasarkan persetujuan product owner; detail pipeline lainnya masih perlu review lintas tim. Dokumen ini memisahkan target kontrak dari implementasi yang berjalan dan bukan pernyataan bahwa seluruh alur AI sudah tersedia.

Acuan implementasi saat ini: router dan schema FastAPI di `backend/app/api/` dan `backend/app/schemas/`. Saat snapshot terakhir diperiksa, runtime API masih memakai prefix `/api` (dan route docs/health masing-masing mengikuti implementasi); keputusan terbaru menetapkan target semua API di bawah `/api/v1`. Maka kontrak di bawah menggunakan path target `/api/v1`, tetapi migrasi route serta OpenAPI runtime belum dilakukan/terverifikasi. Jangan menyamakan path target dengan route aktif sampai implementasinya dimigrasikan.

Product decisions confirmed:
- Semua API publik aplikasi memakai prefix `/api/v1`.
- Satker mengajukan program beserta detail dan file TOR/RAB; Satker tidak memulai AI review.
- ROCAN yang memicu review. Pemicu ROCAN memulai pipeline asinkron otomatis, bukan berarti model/worker sudah terimplementasi.
- Satker dapat melihat progress hanya untuk pengajuan miliknya; ROCAN dapat melihat seluruh progress.

Endpoint pipeline dan progress di bagian 4 adalah kontrak target/usulan implementasi, kecuali endpoint submission existing yang saat ini sudah tersedia di path lama.

### 1.1 Target route prefix dan migrasi

Seluruh route aplikasi—auth, akun, Master RO, pengajuan/resubmisi, checklist, notifikasi, health, serta API dokumentasi—harus memakai `/api/v1`. Route tanpa `/api` seperti `/health` boleh dipertahankan hanya sebagai alias compatibility/internal health probe, bukan API contract versioned. Path lama `/api/...` adalah implementasi saat ini dan perlu dimigrasikan; jangan merilis dua kontrak paralel tanpa keputusan compatibility/deprecation.
## 1. Keputusan kontrak yang aman untuk MVP

- Target kontrak: semua endpoint publik menggunakan prefix `/api/v1`. Implementasi runtime belum dimigrasikan; bagian endpoint existing di bawah menunjukkan target path, dengan path lama dicatat sebagai fakta implementasi sampai migrasi selesai.
- Request/response JSON memakai UTF-8. Upload TOR/RAB memakai `multipart/form-data` dan menerima PDF.
- Endpoint terproteksi menggunakan `Authorization: Bearer <access_token>`. Role aktual: `super_admin`, `rocan`, dan `satker`.
- Timestamp menggunakan format ISO 8601/RFC 3339 dengan timezone.
- Respons error aktual FastAPI umumnya berbentuk `{"detail":"..."}` atau `{"detail":[...]}` untuk validasi. Belum ada envelope universal `success/data/error/meta`; kontrak ini tidak mengasumsikan envelope tersebut.
- HTTP code yang dipakai mengikuti tiap endpoint: antara lain 200, 201, 202 pada ingestion yang terdaftar, 204, 401, 403, 404, 409, 413, 422, dan 503. Klien harus menangani kode per endpoint, bukan mengandalkan hanya 400/500.
- Jangan gunakan `satker_id`, nama pengunggah, reviewer ID, atau identitas lain yang dikirim klien sebagai sumber otoritatif jika nilainya dapat diturunkan dari token atau record database.
- Data file/storage path internal tidak boleh dianggap sebagai URL publik. Response submission saat ini masih mencakup path file; perubahan penyamaran field itu perlu perubahan implementasi/schema tersendiri.
- Endpoint AI review, detail hasil, finalisasi ROCAN, progress task, integrasi Tim 1→Tim 2, export, dan feedback belum tersedia sebagai API backend terverifikasi. Jalur di bagian 4 adalah PROPOSAL.

## 2. Identitas dan alur komponen

```text
Frontend Satker/ROCAN
        │ HTTPS + Bearer access token
        ▼
FastAPI application ── PostgreSQL: akun, Master RO, pengajuan, checklist, notifikasi
        │
        ├── (usulan) Celery/Redis: job review asinkron dan progress
        ├── (usulan) worker/orchestrator → format checks / model substansi / RAG-kategorisasi
        └── (existing ingestion components; live end-to-end status belum dibuktikan)
```

Tim/owner yang tertulis di bawah kontrak usulan mengikuti pembagian kerja yang dibagikan user sebagai draft; ownership perlu dikonfirmasi tim. Internal ML service endpoints, bila dipilih, harus berada di jaringan internal dan memakai service authentication yang disepakati—bukan endpoint publik tanpa perlindungan.

## 3. Endpoint yang sudah ada di backend

### Autentikasi

| Method & path | Akses | Request | Respons sukses | Catatan |
|---|---|---|---|---|
| `POST /api/v1/auth/login` | Public | JSON `{"nip":"string","password":"string"}` | 200 `TokenResponse`: `access_token`, `refresh_token`, `token_type`, `expires_in` (detik) | Kredensial salah → 401. |
| `POST /api/v1/auth/refresh` | Public + refresh token | JSON `{"refresh_token":"string"}` | 200 `TokenResponse` | Refresh token dirotasi; Redis diperlukan. Invalid/expired → 401; Redis gagal → 503. |
| `POST /api/v1/auth/logout` | Public + refresh token | JSON `{"refresh_token":"string"}` | 200 `{"message":"string"}` | Menghapus sesi refresh bila Redis tersedia; access token yang telah diterbitkan berlaku hingga expiry. |

### Manajemen akun

| Method & path | Akses | Request | Respons sukses |
|---|---|---|---|
| `POST /api/v1/users` | `super_admin` | JSON `{nip, nama, password, role, email?}`; password 8–128 char; role `super_admin\|rocan\|satker` | 201 `UserResponse`: `{id,nip,nama,role,email,is_active,created_at,updated_at}`; NIP duplikat → 409. |
| `GET /api/v1/users?role=` | `super_admin` | Query `role` opsional | 200 array `UserResponse`. |
| `PUT /api/v1/users/{user_id}` | `super_admin` | JSON subset `{nip?,nama?,password?,role?,email?,is_active?}` | 200 `UserResponse`; 404/409. Deaktivasi mencabut refresh sessions. |
| `DELETE /api/v1/users/{user_id}` | `super_admin` | UUID path | 204; soft-deactivate dan cabut refresh sessions. |

### Master RO

Master RO adalah istilah proyek untuk master pilihan dropdown pengajuan Satker, bukan CRUD entitas RO tunggal atau dokumen acuan. Bentuk datanya hierarchy Program → Kegiatan → KRO → RO beserta Unit Eselon I/II dan Prioritas dari dataset RENJA. Endpoint `GET /api/v1/master-data/*` di bawah merupakan proposal route read-only untuk mengisi pilihan hierarchy. Implementasi runtime saat ini memiliki CRUD `/api/master-ro`, tetapi route itu belum mewakili seluruh Master RO sesuai definisi produk; status aktual jangan disamakan dengan route proposal.

| Method & path | Akses | Request | Respons sukses |
|---|---|---|---|
| `POST /api/v1/master-ro` | `rocan` | JSON `{"kode":"string","deskripsi":"string"}` | 201 `MasterROResponse`; kode duplikat → 409. |
| `GET /api/v1/master-ro?search=&active=` | Bearer user | Query `search` string opsional, `active` boolean opsional | 200 array `MasterROResponse`. Pencarian pada kode/deskripsi. |
| `GET /api/v1/master-data/programs?fiscal_year=2026` | `satker`, `rocan` | `fiscal_year` wajib; tahun dengan dataset tersedia | 200 daftar `{code,name}` Program unik dari master pilihan pengajuan Satker. |
| `GET /api/v1/master-data/activities?program_code=...&fiscal_year=2026` | `satker`, `rocan` | `program_code`, `fiscal_year` wajib | 200 Kegiatan yang berelasi dengan Program. |
| `GET /api/v1/master-data/kros?activity_code=...&fiscal_year=2026` | `satker`, `rocan` | `activity_code`, `fiscal_year` wajib | 200 KRO yang berelasi dengan Kegiatan. |
| `GET /api/v1/master-data/ros?kro_code=...&fiscal_year=2026` | `satker`, `rocan` | `kro_code`, `fiscal_year` wajib | 200 RO yang berelasi dengan KRO, termasuk metadata pilihan terkait `unit_eselon1`, `unit_eselon2`, `prioritas_check`. Keempat endpoint adalah operasi baca master pilihan dropdown, bukan CRUD dokumen acuan. |‌
| `PUT /api/v1/master-ro/{master_ro_id}` | `rocan` | JSON subset `{kode?,deskripsi?,is_active?}` | 200 `MasterROResponse`; 404/409. |
| `DELETE /api/v1/master-ro/{master_ro_id}` | `rocan` | UUID path | 204; menonaktifkan record. |

### Pengajuan dan resubmisi TOR/RAB

| Method & path | Akses | Request | Respons sukses |
|---|---|---|---|
| `POST /api/v1/review-requests` | `satker` | `multipart/form-data`: `program_code`, `program_name`, `activity_code`, `activity_name`, `kro_code`, `kro_name`, `ro_code`, `ro_name`, `fiscal_year`, `proposal_category` (K1–K4), `description`, `tor_file` PDF, `rab_file` PDF. Nilai hierarchy diverifikasi terhadap master pilihan dropdown yang tersimpan; Unit Eselon I/II dan Prioritas diturunkan server-side dari master pilihan, bersifat read-only di UI, dan tidak dikirim sebagai authoritative client fields. | 201 response berisi `id`, pengaju dari token, detail pengajuan yang tersimpan, `status`, versi, dan waktu submit—tidak mengembalikan filesystem path. Status awal `menunggu_review`; submission tidak memulai AI review. | 

Sumber master data dropdown: `dokumen-pendukung/Daftar RO, KRO, Program/laporan_renja_2026(Laporan RENJA KL).csv`; kolom yang dipakai `program`, `kegiatan`, `kro`, `ro`, `unit_eselon1`, `unit_eselon2`, `prioritas_check`. API target mengembalikan pilihan bertingkat yang diambil dari baris sumber; Unit Eselon I/II dan `prioritas_check` ditetapkan dari pilihan hierarchy, read-only untuk Satker. Dataset ini TA 2026; jangan memakai untuk tahun lain tanpa dataset dan validasi yang cocok. Nilai kode hierarki berupa gabungan kode dan nama, misalnya `059.GH-Program Komunikasi Publik dan Media`, `4511-Implementasi ...`, `PBM-Kebijakan ...`, `001-Rekomendasi ...`. Endpoint master-data sebaiknya mengembalikan kode terpisah dari label dengan mem-parsing delimiter pertama `-` pada kolom, sambil mempertahankan nilai sumber mentah; validasi perlu menangani whitespace, kutip CSV, kode berawalan nol, dan label yang mengandung tanda hubung.

Field hierarki `program → activity → KRO → RO` dipilih bertingkat (pilihan anak dibatasi pilihan induk). Kode dan label wajib dikirim untuk setiap pilihan dan divalidasi konsistensinya terhadap data referensi. `fiscal_year` wajib angka tahun empat digit yang dataset-nya tersedia; field ini memilih dataset referensi anggaran TA. Untuk dataset sumber TA 2026, backend menggunakan CSV yang disebutkan pada bagian sumber master data. `proposal_category` wajib salah satu `K1`, `K2`, `K3`, `K4`, dengan label: K1 RO Wajib; K2 RO Prioritas Strategis; K3 RO Strategis/Diskresioner; K4 RO Non-Strategis. TOR dan RAB masing-masing wajib PDF tervalidasi. Schema detail response dan kode hierarki resmi sudah dirujuk pada dataset di atas; implementasi endpoint master-data dan migration dataset masih proposal, perlu dibuat dan diverifikasi.
| `GET /api/v1/review-requests` | `satker` (record sendiri), `rocan` (semua) | Query opsional `status`, `submitted_from`, `submitted_to` (datetime), `program_code`, `activity_code`, `kro_code`, `ro_code`, `fiscal_year`, `proposal_category` | 200 array `ReviewRequestResponse`. |
| `POST /api/v1/review-requests/{request_id}/resubmit` | `satker` pemilik | `multipart/form-data`: metadata hierarchical anggaran/category yang direvisi (mengikuti field submission) dan `tor_file`, `rab_file` PDF | 201 `ReviewRequestResponse`; perlu status `selesai_revisi`; batas resubmisi berlaku. Metadata versi sebelumnya dipertahankan sebagai riwayat. |

Validasi upload saat ini meliputi ekstensi `.pdf`, MIME `application/pdf`, ukuran maksimum konfigurasi, file tidak kosong, dan signature `%PDF-`. Error ukuran terlalu besar: 413; format/signature tidak sesuai: 422. Nilai pengajuan harus cocok dengan master pilihan anggaran Program/Kegiatan/KRO/RO yang tersedia untuk tahun terkait; istilah Master RO tidak berarti lookup CRUD entitas RO terpisah.

### Checklist manual ROCAN

`ChecklistItemInput` memuat `item_id` opsional, `display_code` opsional, `inspection_type` (`format_completeness|substance|tor_rab_alignment|categorization`), `criterion`, `instructions?`, `pass_criteria?`, `source?`, `parent_item_id?`, dan `evidence_requirements` object (default `{}`). Screening 2 wajib tepat satu item bertipe `categorization`; Screening 1 tidak boleh memuat item kategorisasi.

| Method & path | Akses | Request | Respons sukses |
|---|---|---|---|
| `POST /api/v1/checklists` | `rocan` | JSON `{nama_versi,screening_1_items:[ChecklistItemInput],screening_2_items:[satu item categorization],activate?:boolean}` | 201 `ChecklistVersionResponse`. |
| `GET /api/v1/checklists` | `rocan` | — | 200 daftar versi. |
| `GET /api/v1/checklists/active` | `rocan` | — | 200 versi aktif; 404 jika belum tersedia. |
| `PUT /api/v1/checklists/{checklist_id}/items` | `rocan` | JSON `{screening_1_items:[...],screening_2_items:[satu item categorization]}` | 200 `ChecklistVersionResponse`; 404 jika tidak ada. |
| `POST /api/v1/checklists/{checklist_id}/activate` | `rocan` | UUID path, tanpa body | 200 `ChecklistVersionResponse`; 404 jika tidak ada. |

### Notifikasi dan health

| Method & path | Akses | Request | Respons sukses |
|---|---|---|---|
| `GET /api/v1/notifications` | Bearer user | — | 200 array notifikasi belum dibaca milik user: `{id,judul,pesan,related_review_id,is_read,created_at}`. |
| `PUT /api/v1/notifications/{notification_id}/read` | Bearer user pemilik | UUID path | 200 objek notifikasi; 404 bila tidak ditemukan atau bukan milik user. |
| `GET /api/v1/health` | Public | — | 200 `{"status":"ok","app":"string","version":"string"}`. Ini liveness, bukan pemeriksaan readiness dependency. |
| `GET /api/v1/docs` | Public | — | Halaman HTML katalog endpoint, input/output dan akses. |
| `GET /api/v1/docs/data` | Public | — | JSON katalog ringkas. |
| `GET /api/v1/openapi.json` | Public | — | OpenAPI runtime. |
| `GET /api/v1/redoc` | Public | — | Halaman dokumentasi interaktif yang memakai OpenAPI runtime. |

## 4. Kontrak target walking skeleton review (belum diimplementasikan)

Bagian ini bukan route backend aktif. Tujuannya menetapkan batas antar komponen dan satu alur mock end-to-end sebelum menghubungkan model sungguhan. Prefix `/api/v1` untuk semua API adalah keputusan yang sudah disetujui; route di bawah tetap membutuhkan implementasi dan verifikasi.

### 4.1 Submission dan pemicu review

Satker hanya bertugas mengajukan program: metadata/detail program beserta dokumen TOR dan RAB. Satker tidak memilih atau memanggil endpoint untuk menjalankan review AI. Submission menyimpan pengajuan dengan status workflow `menunggu_review`; endpoint ini tidak otomatis menjalankan review.

Setelah submission diterima, ROCAN memeriksa pengajuan lalu memicu review secara eksplisit. Pemicu ROCAN menjalankan pipeline secara otomatis/asinkron—ROCAN tidak perlu memanggil setiap langkah format, substansi, alignment, dan kategorisasi satu per satu.

`POST /api/v1/review-requests/{request_id}/start-review` — role `rocan`, Bearer JWT; response `202 Accepted`.

Request body boleh kosong pada MVP; semua pemeriksaan yang telah dikonfigurasi pada versi checklist aktif dijalankan. Subset checks hanya boleh ditambahkan bila ada keputusan produk. Endpoint hanya menerima pengajuan dalam status `menunggu_review`; pengajuan lain → 409. Pemicu ganda ketika job masih berjalan tidak membuat job duplikat: kembalikan task aktif yang sama. Retry setelah job gagal perlu kebijakan tersendiri dan tidak boleh menghapus jejak job sebelumnya.

Proposed response:

```json
{
  "review_request_id": "<UUID>",
  "task_id": "<UUID>",
  "status": "queued",
  "submitted_at": "<RFC3339 timestamp>"
}
```

### 4.2 Lihat progress pengajuan

`GET /api/v1/review-requests/{request_id}/progress` — Satker boleh mengakses hanya pengajuannya sendiri; ROCAN boleh mengakses semua pengajuan. Pengguna lain menerima 404 atau 403 sesuai policy keamanan yang dipilih konsisten. Progress melekat pada pengajuan, sehingga Satker tidak perlu mengetahui `task_id` internal.

```json
{
  "review_request_id": "<UUID>",
  "task_id": "<UUID|null>",
  "status": "not_started|queued|running|succeeded|failed",
  "current_step": "format_check|substance_check|tor_rab_alignment|categorization|null",
  "steps": [
    {"name":"format_check","status":"queued|running|succeeded|failed|skipped","started_at":null,"completed_at":null}
  ],
  "created_at": "<RFC3339 timestamp|null>",
  "updated_at": "<RFC3339 timestamp|null>",
  "error": null
}
```

Status task di atas terpisah dari `ReviewRequestStatus`. Progress ditampilkan berdasarkan status langkah yang benar-benar dipersist; jangan mengirim persen atau estimasi durasi tanpa dasar. Endpoint task detail berbasis `task_id` tidak diperlukan untuk frontend MVP kecuali muncul kebutuhan operasional tambahan.

### 4.3 Ambil hasil review

`GET /api/v1/review-requests/{request_id}/results` — role `rocan`; status belum siap dapat dikembalikan sebagai 409/404 setelah dipilih konsisten. Response final perlu menyimpan hasil AI terpisah dari hasil final ROCAN. Bentuk hasil harus mengikuti checklist aktif/version yang dipakai.

Proposed result item minimum:

```json
{
  "item_id": "<stable checklist item ID>",
  "display_code": "<source code or null>",
  "inspection_type": "format_completeness|substance|tor_rab_alignment|categorization",
  "status": "Sesuai|Tidak Sesuai atau perlu revisi|Terjadi Kesalahan pada proses",
  "explanation": "<reasoning or process-safe explanation>",
  "evidence": [],
  "references": []
}
```

`evidence` and `references` are structured according to each checklist item's requirements, not a universal required quote field. Any RAG citation must preserve source document and location provenance. Urgency uses the product's Category 1–4 vocabulary; do not map categories to `RO1`–`RO4` or prescribe consequences until ROCAN confirms semantics.

### 4.4 Finalisasi oleh ROCAN

`PUT /api/v1/review-requests/{request_id}/results/final` — role `rocan`. Request carries the reviewed result payload and an explicit decision mapping to the existing review status. This is a proposal: audit/version history, concurrency control, notification timing, and whether finalization also sends feedback to Satker require agreement before implementation.

Potential response: `{review_request_id, finalized_at, status, result_version}`. Do not accept `reviewer_id` as authority from request body; derive user ID from authenticated principal.

## 5. Service extraction/chunking dokumen submission dengan Docling kampus

- Tim menyediakan service Docling sebagai dependency HTTP eksternal; backend memanggil service yang disediakan kampus. Deployment/hosting Docling bukan tanggung jawab aplikasi ini.
- Tujuannya ekstraksi konten dan chunking TOR/RAB untuk konsumsi pipeline review; Docling yang lambat adalah risiko latency yang diketahui dan perlu diukur.
- Pemanggilan dilakukan asynchronous melalui worker setelah ROCAN memicu review, bukan pada request HTTP submission Satker.
- Docling adalah HTTP service eksternal yang disediakan BTD UGM, base URL `https://dts-lab.web.id/docling`; aplikasi memanggil API kampus dan tidak men-deploy Docling sendiri.
- Endpoint/file mode: `POST /v1/convert/file`; untuk dokumen besar gunakan `POST /v1/convert/file/async`, lalu poll `GET /v1/status/poll/{task_id}` dan ambil hasil `GET /v1/result/{task_id}`. Panduan merekomendasikan async untuk dokumen di atas sekitar 40 halaman. Jalur sinkron dapat memakan sekitar 118 detik untuk 100 halaman berdasarkan pengukuran dalam panduan; itu angka referensi service, bukan SLA.
- Untuk ekstraksi + chunking, gunakan `POST /v1/chunk/hierarchical/file` atau varian async yang tercantum pada API aktual. Hindari endpoint `chunk/hybrid/*` sesuai peringatan panduan. Validasi bahwa response mempunyai chunks dan tidak kosong sebelum melanjutkan.
- Bila memanggil conversion, field output dapat meminta `md` dan/atau `json`; untuk OCR dokumen Indonesia gunakan `do_ocr=true` dan `ocr_lang=id` sesuai kebutuhan. Perhatikan: satu file menghasilkan JSON; multi-file dapat menghasilkan ZIP.
- Detail parameter dan format response lengkap perlu diverifikasi melalui OpenAPI service `https://dts-lab.web.id/docling/docs` sebelum implementasi, sebab panduan pengguna tidak menjamin semua schema/lifecycle stabil.
- Progress review perlu memisahkan tahap Docling extraction/chunking dari pemeriksaan berikutnya, agar durasi lambat dapat terlihat. Simpan task status/timestamp per tahap; jangan mengklaim persentase atau estimasi sisa waktu tanpa basis terukur.
- Timeout pemanggil tidak membuktikan job Docling remote gagal; jika service memberikan task ID, worker harus memeriksa status/result sebelum submit ulang agar tidak menduplikasi pekerjaan.
- Bila Docling tetap lambat, ukur tahap upload→submit Docling→poll/ambil hasil→normalisasi/chunking secara nyata. Optimasi (async endpoint, batching, concurrency, cache, ukuran dokumen) baru ditentukan berdasarkan pengukuran dan batas layanan kampus; jangan membuat instance Docling sendiri.
- Hasil extraction/chunks harus mempertahankan ID dokumen sumber serta lokasi halaman/section yang tersedia untuk provenance. Payload final detailnya menunggu validasi schema service.

## 6. Internal service boundaries (proposed, service-to-service only)

Internal endpoints are optional. The team may instead use direct Python service interfaces if components deploy in one backend. If HTTP services are split, use private network/service authentication, request correlation ID, bounded timeouts, and typed contracts. Never expose `/internal/*` model or retrieval services directly to browsers.

- Format check input: `review_request_id`, checklist version and applicable items, plus authorized document references. Avoid sending full file paths publicly. Output: per-item status, explanation, and provenance evidence.
- Substansi check input: `review_request_id`, selected checklist items and the minimum extracted context needed for those items. Output: per-item result, model/service version, evidence provenance, and an explicit mock indicator when using mock behavior. Confidence is optional and must not be presented as calibrated unless validated.
- RAG retrieval input: query, optional item/context, bounded `top_k`, and approved metadata filters. Output: chunks with stable chunk/document IDs, text, page/section locator, source title, and relevance score. Exact filter fields, score semantics, corpus authorization, and active-document behavior need agreement.
- Kategorisasi input: criteria results plus context required by the approved rubric. Output: one recommendation in Category 1–4 with justification and traceable evidence. Whether categorization is deterministic or model-assisted remains a product/technical decision; do not invent a numeric urgency mapping.

A mock response must match the agreed schema, be labeled mock/non-production, and never be stored or shown as a real AI verdict without that label.

## 7. Status vocabularies: keep domains separate

Existing persisted `ReviewRequestStatus` values are `menunggu_review`, `dalam_proses`, `siap_diverifikasi`, `selesai_revisi`, `selesai_disetujui`, and `gagal` (confirm exact casing/serialization from runtime OpenAPI). These are workflow states. Checklist verdict values are `Sesuai`, `Tidak Sesuai atau perlu revisi`, and `Terjadi Kesalahan pada proses`. Screening 2 recommendation is Category 1–4. Job/task state is a separate proposed vocabulary. Never reuse one enum for all four concepts.

## 8. Perbedaan penting dari draft awal Sonnet

1. Semua endpoint publik memakai prefix `/api/v1`; runtime route masih perlu dimigrasikan dan diverifikasi.
2. submission Satker berisi Program/Kegiatan/KRO/RO terpilih, tahun anggaran, `proposal_category`, description, TOR PDF, dan RAB PDF. Eselon I/II dan Prioritas diturunkan server-side dari reference row yang dipilih; jangan menerima nilai itu dari client sebagai input authoritative.
3. `POST /api/v1/review-requests` hanya menerima pengajuan dan tidak memulai AI review.
4. ROCAN memicu review eksplisit melalui `POST /api/v1/review-requests/{request_id}/start-review`; pemicu menjalankan pipeline terkonfigurasi secara asynchronous. Satker tidak mempunyai trigger/retry review.
5. Progress tersedia di `GET /api/v1/review-requests/{request_id}/progress`: Satker hanya melihat pengajuannya sendiri, ROCAN melihat semua. Otorisasi harus memeriksa ownership di server-side.
6. Backend belum memakai envelope umum `success/data/error/meta`; jangan membuat frontend bergantung pada bentuk response yang belum diimplementasikan.
7. Gunakan bearer auth dan RBAC. Service-to-service auth untuk komponen internal masih perlu dipilih.
8. Status workflow, per-item, task, dan kategori adalah domain berbeda. Nilai urgency `RO1`–`RO4`, `PERLU_KLARIFIKASI`, `TIDAK_RELEVAN`, dan rekomendasi `TOLAK/REVISI_*` belum dikonfirmasi.
9. Jangan mengirim raw `document_text` TOR/RAB lintas layanan secara default. Tetapkan extraction/file access, data residency, dan provenance; kirim data minimum yang diperlukan.
10. Endpoint hasil review, finalize, export, feedback, dan internal ML masih proposal. Model database atau mock code bukan bukti route ada.

## 9. Keputusan yang masih perlu disepakati sebelum kontrak v1 dibekukan

- Payload detail program apa saja yang diwajibkan selain field yang dicantumkan pada bagian submission (mis. deskripsi panjang opsional, field kode/label per hierarchy)? NIP/user identity diperoleh dari token, bukan body.
- Sumber data dropdown bertingkat Program/Kegiatan/KRO/RO serta skema kode/label dan aturan validasi parent-child.
- Data statis/mock Unit Eselon I, Unit Eselon II dan Prioritas: siapa yang memberi nilai resmi, field kode/nama, dan apakah semua user/semua submission memakai nilai mock yang sama.
- Semantik kategori K1–K4 sudah diberikan: K1 RO Wajib; K2 RO Prioritas Strategis; K3 RO Strategis/Diskresioner; K4 RO Non-Strategis. Konfirmasi apakah kategori ini hanya deklarasi Satker atau harus divalidasi server terhadap RO terpilih.
- Semantik kategori 1–4 pada hasil Screening 2 dan aturan fallback; jangan menyamakan otomatis dengan K1–K4 kategori usulan tanpa keputusan eksplisit.
- Struktur evidence/provenance per tipe checklist, termasuk locator halaman, section, tabel/baris/sel, dan sumber regulasi jika item memerlukannya.
- Integrasi model: HTTP internal vs library/service dalam backend; format input minimum, timeout, error/retry, mock flag, versi model, dan batas ukuran context.
- Retrieval API: pemilik endpoint, filter/metadata, top-k, score interpretation, otorisasi dokumen aktif, dan payload citation.
- Endpoint hasil/finalisasi: schema hasil, version/audit trail, aturan concurrency, perubahan workflow state, dan notification timing.
- Progress storage: retensi task, retry setelah gagal, polling interval; progress per langkah yang disimpan. Role/ownership sudah diputuskan: Satker miliknya saja, ROCAN semua.
- Tim 1→Tim 2: apakah JSON integration contract yang ada di `docs/api/team1-team2/` menjadi jalur submission resmi atau tetap terpisah dari submission Satker.
- Error envelope: tetap FastAPI `detail` untuk MVP atau adopsi envelope ber-versioning; jangan mengubah response existing tanpa keputusan kompatibilitas.
- File storage access, klasifikasi/retention data, ukuran file, batas payload, TLS, rate limits, request ID, dan deployment topology.

## 10. Urutan walking skeleton yang disarankan

1. Kunci bagian existing dan keputusan pipeline minimum di atas.
2. Generate/validasi OpenAPI untuk endpoint existing; gunakan schema yang runtime app hasilkan, bukan snapshot buatan tangan.
3. Sepakati JSON Schema + contoh request/response untuk trigger, task status, dan satu hasil mock per checklist item.
4. Buat mock service/provider deterministik dan test contract; labeli output mock.
5. Uji alur minimum: submission → trigger → task queued/running → mock result → ROCAN finalization, dengan auth, ownership, status transition dan notifikasi diuji pada tiap boundary.
6. Baru ganti mock satu dependency pada satu waktu; laporkan unit contract tests terpisah dari live service tests.

Tidak ada perubahan endpoint/requirements `.kiro` yang dilakukan oleh dokumen draft ini. Persetujuan tim dan pemilik proyek diperlukan sebelum proposal pipeline menjadi implementation requirement.