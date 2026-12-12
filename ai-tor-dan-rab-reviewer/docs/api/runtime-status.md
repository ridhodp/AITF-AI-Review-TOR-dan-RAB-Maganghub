# Status Runtime Backend

Dokumen ini mencatat **apa yang benar-benar ada di kode backend saat ini**, bukan target. Target ada di [`contract.md`](contract.md).

| Atribut | Nilai |
|---|---|
| Diverifikasi terhadap | `backend/app/main.py`, `backend/app/api/*.py`, `backend/app/schemas/*.py`, `backend/app/models/*.py` |
| Tanggal verifikasi | 18 November 2026 |
| Tes terakhir yang tercatat | 20 November 2026: 500 passed, 1 skipped (image lokal tanpa Docling/pypdfium2: `--ignore` `test_ingestion_pipeline.py`, `test_acuan_tables.py`, `test_reingest_scripts.py`, `test_doclingo.py`, `integration/test_ingestion_interrupted.py`; termasuk tes integrasi PostgreSQL). CI menjalankan semuanya. |

"Ada" berarti route dan implementasi ada di kode. Bukan bukti route sudah di-deploy, siap produksi, atau sudah diuji end-to-end.

## 1. Selisih utama dengan kontrak

| Area | Runtime | Kontrak |
|---|---|---|
| Review AI (pemicu, pipeline) dan progres | Pemicu, `retry-review`, `progress`, dan orkestrator T1-T8 ada dan berjalan dari PDF sungguhan. Ekstraksi dan pemeriksaan aturan (Bagian I, III, IV.B-D) memakai kode Tim A; substansi memakai LLM Tim A (I.M-I.R) dan LLM Tim B (`llm`, `llm_rag`); kategorisasi memakai prompt Tim B dan hanya membaca TOR, jadi tetap berjalan walau pencarian dokumen acuan gagal | Kontrak 3.5 |
| Hasil review dan finalisasi | Ada (§3.6); `hasil_reviews` ditulis tahap agregasi, yang baru tercapai setelah modul ekstraksi Tim 1 terisi | Kontrak §3.6 |
| Sampel kurasi saat finalisasi | Belum (task 19) | §3.10 |
| Tabel acuan BAS/SBM | Tidak dibangun aplikasi: JSON statis + lookup modul Tim 1 (PRD K-28) | Kontrak §3.9 |
| Paginasi daftar (`limit`, `offset`, `X-Total-Count`) | Ada di semua endpoint daftar (helper `app/core/pagination.py`); frontend belum mengirim `limit` | Kontrak §1 |
| Bentuk unit di `UserResponse` | Datar: `unit_eselon1_code`, `unit_eselon1_name`, ... | Objek `unit_eselon1: {code, name}` (§3.2) |

## 2. Model database (ORM — PRD v2 selesai)

Seluruh model `backend/app/models/` telah diselaraskan dengan PRD v2:

- **User** — termasuk `unit_eselon1/2_code/name` untuk peran `satker`
- **MasterRORow** — satu tabel Master RO per tahun anggaran, diisi manual ROCAN (migration `0003`)
- **ChecklistVersion** — tanpa `file_path` (input manual); item tersimpan di JSONB
- **ChecklistBuiltinItem** — item checklist bawaan Tim 1 (migration `0005`; `applies_to` di `0006`), diisi `scripts/import_checklist_builtin_items.py`
- **ReferenceDocument + ReferenceTable + ReferenceTableRow** — dokumen acuan dan tabel BAS/SBM
- **ReviewRequest** — schema PRD v2: `fiscal_year`, `title`, `description`, `proposal_category`, `hierarchy_snapshot`, `tor/rab_storage_key/sha256/filename/size_bytes`, `resubmission_count`
- **ReviewRun + PipelineStage + ExtractionResult** — pipeline T1–T8
- **HasilReview + HasilFinalEdit** — hasil AI immutable + riwayat edit ROCAN
- **CurationSample, CurationExport** (tabel `notifications` dihapus di migration `0002`)

Migrasi: satu file `backend/migrations/versions/0001_initial_schema_v2.py` (down_revision=None); skema lama dihapus.

Semua kolom enum memakai `values_callable=enum_values` (`app/core/database.py`) sehingga yang disimpan adalah VALUE (`super_admin`), sama dengan label enum PostgreSQL. `tests/test_enum_columns.py` memeriksa setiap kolom enum.

## 3. Route terdaftar

Autentikasi: `Authorization: Bearer <access_token>`. Error: `{"detail": "..."}`.

### Auth — `/api/v1/auth`

| Method & path | Input | Output |
|---|---|---|
| `POST /api/v1/auth/login` | `{username, password}` | `{access_token, refresh_token, token_type, expires_in}`; 401 bila salah; 422 bila username > 100 atau kata sandi > 128 karakter; 429 + `Retry-After` setelah 5 kali gagal untuk username yang sama (15 menit sejak kegagalan pertama). |
| `POST /api/v1/auth/refresh` | `{refresh_token}` | Token pair baru (rotasi); Redis gagal → 503. |
| `POST /api/v1/auth/logout` | `{refresh_token}` | `{message}`; sesi refresh dicabut. |
| `POST /api/v1/auth/change-password` | Bearer (semua peran), `{current_password, new_password}` | Token pair baru; sesi refresh lain dicabut. Kata sandi saat ini salah → 400; aturan panjang/sama dengan lama → 422; Redis gagal → 503. |
| `GET /api/v1/auth/me` | Bearer (semua peran) | `UserResponse` pengguna yang login; token tidak valid, refresh token, atau akun nonaktif → 401. |

Akun nonaktif saat login juga 401 dengan pesan generik yang sama (tidak ada 403).

### Users — `/api/v1/users` (`super_admin`)

| Method & path | Input | Output |
|---|---|---|
| `POST /api/v1/users` | `{username, password, role, unit_eselon1_code?, unit_eselon1_name?, unit_eselon2_code?, unit_eselon2_name?}` | 201 `UserResponse`; username sudah dipakai (tanpa membedakan huruf besar/kecil) 409; format username salah 422; aturan unit dilanggar 422. |
| `GET /api/v1/users?role=` | — | `UserResponse[]` |
| `PUT /api/v1/users/{user_id}` | Subset field POST + `is_active?` | `UserResponse`; penonaktifan mencabut sesi; aturan unit dilanggar 422. |
| `DELETE /api/v1/users/{user_id}` | — | 204; soft-deactivate + cabut sesi. |

`user_id` bukan UUID → 422.

`UserResponse`: `{id, username, role, is_active, unit_eselon1_code, unit_eselon1_name, unit_eselon2_code, unit_eselon2_name, created_at, updated_at}`.

Aturan unit (dicek pada kondisi akhir akun, setelah update digabung dengan data lama):
- `role=satker`: kode Unit Eselon I dan II wajib (spasi di-trim; string kosong dianggap tidak diisi). Pasangan kode harus ada di daftar satuan kerja (`/api/v1/units`); nama unit diisi dari daftar, nama yang dikirim diabaikan. Pada `PUT`, pemeriksaan hanya bila unit atau peran berubah.
- Peran lain: keempat field unit harus kosong. Mengubah Satker menjadi peran lain harus sekaligus mengosongkan unit.
- `GET /users` berpaginasi (`limit` bawaan 50, `X-Total-Count`).

`PUT` dengan `null` untuk `username`, `password`, `role`, atau `is_active` → 422 (hilangkan field bila tidak diubah). Field unit boleh `null` untuk mengosongkan. Akun tidak punya nama dan email sejak migration `0008`. 409 "Username sudah dipakai" hanya untuk pelanggaran keunikan username.

Username: huruf dan angka saja, 3–30 karakter, unik dan dicocokkan tanpa membedakan huruf besar/kecil, ditampilkan sesuai ketikan; spasi di awal/akhir dibuang (kata sandi tidak). Kolom `nip` diganti `username` di migration `0004`.

Super admin pertama dibuat dengan `backend/scripts/create_superadmin.py` (lihat docstring skrip). Untuk development/demo, `backend/scripts/seed_master_ro_dummy.py` mengisi 3 baris Master RO contoh (aktif; `--hidden` untuk tersembunyi) beserta unit kerja dan satuan kerjanya, agar akun Satker bisa dibuat.

### Master data — `/api/v1/master-data`

| Method & path | Role | Query | Output |
|---|---|---|---|
| `GET /api/v1/master-data/fiscal-years` | semua peran | `include_hidden` (hanya `rocan`) | `[{fiscal_year, active_row_count, row_count}]` tahun dengan baris aktif, terbaru dulu; ROCAN dengan `include_hidden=true` juga tahun yang semua barisnya tersembunyi |
| `GET /api/v1/master-data/programs` | `satker`, `rocan` | `fiscal_year` (+ filter unit untuk ROCAN) | `CodeLabel[]` |
| `GET /api/v1/master-data/activities` | `satker`, `rocan` | + `program_code` | `CodeLabel[]` |
| `GET /api/v1/master-data/kros` | `satker`, `rocan` | + `activity_code` | `CodeLabel[]` |
| `GET /api/v1/master-data/ros` | `satker`, `rocan` | + `kro_code` | `MasterRORow[]`; `id` = `master_ro_row_id` |

Satker selalu disaring per pasangan Unit Eselon I + II akunnya (query filter unit diabaikan); Satker tanpa unit → 422. Hanya baris **aktif**. Tahun tanpa baris aktif → 404 berpesan Indonesia.

Kelola baris (`rocan`, kontrak §3.3.3): `GET /rows` (termasuk tersembunyi, paginasi), `POST /rows` (baris baru tersembunyi), `PUT /rows/{id}`, `DELETE /rows/{id}`, `POST /rows/{id}/activate|deactivate`, `POST /fiscal-years/{tahun}/activate`. Unit dikirim sebagai `unit_eselon1_code` + `unit_eselon2_code` dan harus ada di daftar satuan kerja (nama dari daftar; tidak ada → 422). Kombinasi kembar → 409; baris yang sudah dipakai pengajuan tidak bisa diubah/dihapus (409), hanya dinonaktifkan. Satu tabel `master_ro_rows` sejak migration `0003` (tabel dataset dan issue dihapus).

Kode: `api/master_ro.py`, `services/master_ro_service.py`, `schemas/master_ro.py`, `models/master_ro.py`. Tes: `tests/integration/test_master_ro_dropdown.py`, `test_master_ro_manage.py`, `test_migrations.py`.

### Satuan kerja — `/api/v1/units`

| Method & path | Role | Input | Output |
|---|---|---|---|
| `GET /api/v1/units` | `rocan`, `super_admin` | — | `[{id, code, name, eselon2: [{id, eselon1_id, code, name}]}]` urut kode |
| `POST /api/v1/units/eselon1` | `rocan` | `{code, name}` | 201; kode sudah dipakai 409 |
| `PUT /api/v1/units/eselon1/{id}` | `rocan` | `{code, name}` | 200; akun Satker dan baris Master RO dengan kode lama ikut diperbarui; 404/409 |
| `POST /api/v1/units/eselon2` | `rocan` | `{eselon1_id, code, name}` | 201; Eselon I tidak ada 404; kode sudah dipakai di Eselon I itu 409 |
| `PUT /api/v1/units/eselon2/{id}` | `rocan` | `{eselon1_id, code, name}` | 200; boleh pindah Eselon I; akun dan baris Master RO dengan pasangan lama ikut diperbarui; 404/409 |

Tabel `unit_eselon1` dan `unit_eselon2` sejak migration `0008`, diisi dari unit yang sudah ada di Master RO dan akun. Kode: `api/units.py`, `services/unit_service.py`. Tes: `tests/integration/test_units.py`, `test_satker_units.py`.

### Review requests — `/api/v1/review-requests`

| Method & path | Role | Input | Output |
|---|---|---|---|
| `POST /api/v1/review-requests` | `satker` | multipart: `master_ro_row_id`, `fiscal_year`, `title`, `description`, `proposal_category`, `tor_file` (PDF ≤20 MB), `rab_file` (PDF ≤20 MB) | 201 `ReviewRequestResponse`. Validasi: row aktif, unit satker cocok, PDF valid. Satker tanpa Unit Eselon II → 422. Review langsung dipicu: status `dalam_proses`; tetap `menunggu_review` bila belum ada checklist aktif; `gagal` bila antrean worker tidak bisa dihubungi. |
| `GET /api/v1/review-requests` | `satker` (miliknya) / `rocan` (semua) | Query `status?`, `fiscal_year?`, `program_code?`, `activity_code?`, `kro_code?`, `ro_code?`, `proposal_category?`, `submitted_from?`, `submitted_to?` (tanggal WIB, inklusif), `limit` (50, maks 200), `offset` | `ReviewRequestResponse[]` terbaru dulu; header `X-Total-Count` |
| `GET /api/v1/review-requests/{id}` | Pemilik `satker`, `rocan` | — | `ReviewRequestResponse` |
| `GET /api/v1/review-requests/{id}/documents/{kind}` | Pemilik `satker`, `rocan` | `kind` = `tor` \| `rab` (lainnya 422) | 200 `application/pdf`, `Content-Disposition: inline` dengan nama file asli. File hilang dari storage → 404. |
| `GET /api/v1/review-requests/{id}/versions` | Pemilik `satker`, `rocan` | — | `ReviewRequestResponse[]` seluruh rantai versi dari versi awal, urut `version_number`; bisa dipanggil dari versi mana pun. |
| `POST /api/v1/review-requests/{id}/resubmit` | Pemilik `satker` | multipart: `tor_file`, `rab_file`, `title?`, `description?`, `proposal_category?` | 201 versi baru; jumlah resubmisi tidak dibatasi (PRD K-35). Hanya dari versi **terbaru** (versi yang sudah punya turunan → 409); baris dikunci (`FOR UPDATE`). Review dipicu seperti pengajuan baru. |
| `POST /api/v1/review-requests/{id}/retry-review` | `rocan` | — | 202 `{review_request_id, run_id, status, started_at}`. Hanya dari `gagal` (lainnya 409); tanpa checklist aktif → 409; antrean tidak tersedia → 503. Run lama tetap tersimpan. |
| `GET /api/v1/review-requests/{id}/progress` | Pemilik `satker`, `rocan` | — | `ProgressResponse`: 8 tahap run terakhir (urutan T1–T8) dengan `status`, `started_at`, `finished_at`, `message`. Belum pernah dipicu → `run_id: null`, semua `menunggu`. Tanpa persentase dan tanpa hasil per item. |

Akses baca (`GET /{id}`, `/documents`, `/versions`, `/progress`): peran selain `satker`/`rocan` → 403 (dicek sebelum mencari ID); tidak ada atau milik Satker lain → 404.

`ReviewRequestResponse`: `{id, satker_id, master_ro_row_id, fiscal_year, title, description, proposal_category, hierarchy_snapshot, tor_filename, tor_size_bytes, tor_sha256, rab_filename, rab_size_bytes, rab_sha256, status, version_number, extraction_path, parent_request_id, resubmission_count, submitted_at, updated_at}`. Storage key **tidak dikirim** ke client.

### Draf pengajuan — `/api/v1/review-request-drafts`

Hanya Satker pemilik; draf Satker lain → 404, peran lain → 403. Draf disimpan di tabel `review_request_drafts`, terpisah dari pengajuan, jadi tidak muncul di daftar, dashboard, atau halaman ROCAN. Maks `MAX_DRAF_PENGAJUAN` (20) draf per Satker, termasuk draf revisi.

| Method & path | Input | Output |
|---|---|---|
| `GET /api/v1/review-request-drafts` | Query `parent_request_id?` (hanya draf revisi versi itu) | `ReviewRequestDraftResponse[]`, terakhir diubah dulu |
| `POST /api/v1/review-request-drafts` | multipart, semua opsional: `parent_request_id` (draf revisi), `master_ro_row_id`, `fiscal_year`, `title`, `description`, `proposal_category`, `tor_file`, `rab_file` | 201. Isian yang diisi tetap diperiksa (PDF, RO aktif dan milik unit, kategori aktif). Draf revisi: induk harus bisa direvisi seperti `resubmit` (409/404), satu draf per versi (409), tanpa `master_ro_row_id`/`fiscal_year` (422). Batas draf → 409. |
| `GET /api/v1/review-request-drafts/{id}` | — | `ReviewRequestDraftResponse` |
| `PUT /api/v1/review-request-drafts/{id}` | multipart seperti `POST` (tanpa `parent_request_id`) + `remove_tor?`, `remove_rab?` | 200. Isian teks yang tidak dikirim dikosongkan; PDF yang dikirim menggantikan yang lama, yang tidak dikirim tetap tersimpan kecuali `remove_*`. |
| `DELETE /api/v1/review-request-drafts/{id}` | — | 204; PDF draf ikut dihapus |
| `GET /api/v1/review-request-drafts/{id}/documents/{kind}` | `kind` = `tor` \| `rab` | 200 `application/pdf`; belum dilampirkan → 404 |
| `POST /api/v1/review-request-drafts/{id}/submit` | — | 201 `ReviewRequestResponse`. Belum lengkap → 422 `Draf belum lengkap: …`. Aturan lainnya sama persis dengan `POST /review-requests` (draf baru) atau `resubmit` (draf revisi; isian kosong ikut versi induk). PDF draf dipakai tanpa diunggah ulang, lalu draf dihapus. |

`resubmit` langsung juga menghapus draf revisi versi tersebut beserta PDF-nya.

`ReviewRequestDraftResponse`: `{id, parent_request_id, parent_version_number, parent_title, master_ro_row_id, fiscal_year, hierarchy {program_code, activity_code, kro_code, ro_code, ro_name}, title, description, proposal_category, tor_filename, tor_size_bytes, rab_filename, rab_size_bytes, created_at, updated_at}`; semua isian boleh `null`.

### Dashboard — `/api/v1/dashboard` (`rocan`, `satker`)

| Method & path | Role | Input | Output |
|---|---|---|---|
| `GET /api/v1/dashboard` | `rocan` (semua), `satker` (miliknya) | Query wajib `fiscal_year` (2020–2100) | `DashboardResponse` (kontrak §3.4.3): `requests`, `master_data`, `units`, `daily`. Satker: `master_data` dan `units` = `null`. Peran lain 403. |

Dihitung per usulan (versi terakhir), status final untuk Lolos/Tidak lolos, `daily` = usulan baru per hari WIB. Kode: `api/dashboard.py`, `services/dashboard_service.py`. Tes: `tests/integration/test_dashboard.py`.

### Hasil review — `/api/v1/review-requests/{id}/...`

| Method & path | Peran | Input | Output |
|---|---|---|---|
| `GET .../result` | `rocan`; pemilik `satker` setelah finalisasi | — | `rocan`: `ReviewResultResponse` (`hasil_ai`, `hasil_final`, `provenance`, …). `satker`: `{review_request_id, hasil_final, decision, finalized_at}`; sebelum finalisasi → 404. Hasil belum ada → 404. |
| `PATCH .../result/final` | `rocan` | `{expected_revision, items?: [{item_id, status?, explanation?, evidence?, change_reason?}], final_category?}` | `ReviewResultResponse`. Bukan `siap_diverifikasi` atau revisi tidak cocok → 409. Item tidak ada, `change_reason` kosong saat status berubah → 422. |
| `GET .../result/history` | `rocan` | — | `[{revision, item_id, field, old, new, change_reason, changed_by, changed_at}]` urut revisi |
| `POST .../finalize` | `rocan` | `{decision, final_category, note?}` | `ReviewResultResponse`; status → `selesai_revisi`/`selesai_disetujui`. Bukan `siap_diverifikasi` → 409. Tanpa notifikasi dan tanpa sampel kurasi. |
| `POST .../verification-without-ai` | `rocan` | — | 201 `ReviewResultResponse`; hanya dari `gagal` (lainnya 409). Hasil dibuat dari run terakhir, semua item `Terjadi Kesalahan pada proses` dengan alasan gagalnya; status → `siap_diverifikasi`. |

Kode: `api/results.py`, `services/result_service.py`, `schemas/result.py`. Aturan akses baca bersama ada di `review_request_service.get_readable_request`.

### Checklist — `/api/v1/checklists` (`rocan`)

| Method & path | Input | Output |
|---|---|---|
| `POST /api/v1/checklists` | JSON `{nama_versi, screening_1_items?, screening_2_items?, activate?}`; screening boleh `null` (disimpan kosong); `activate` bawaan `false` | 201 `ChecklistVersionResponse`; `activate: true` dengan screening kosong → 422 |
| `GET /api/v1/checklists` | — | Riwayat versi |
| `GET /api/v1/checklists/active` | — | Versi aktif; 404 bila belum ada |
| `PUT /api/v1/checklists/{id}/items` | JSON `{screening_1_items?, screening_2_items?}`; yang `null` tidak diubah, minimal satu dikirim | Versi diperbarui; versi yang sudah dipakai review → 409 |
| `POST /api/v1/checklists/{id}/activate` | — | Versi diaktifkan; Screening 1 atau 2 masih kosong → 422 |
| `DELETE /api/v1/checklists/{id}` | — | 204; versi aktif atau sudah dipakai review → 409 |

`ChecklistVersionResponse` memuat `is_complete` (Screening 1 punya item aktif dan Screening 2 terisi) dan `in_use` (sudah dipakai review). Pada `GET /checklists`, `in_use` dicek dengan satu query untuk seluruh halaman.

Dua jenis item (kontrak §3.7):
- **Item bawaan Tim 1** (`builtin: true`) disalin dari tabel `checklist_builtin_items` ke setiap versi baru, aktif semua, di awal Screening 1. ROCAN hanya bisa mengubah `enabled`. Isian lain yang dikirim diabaikan, dan item bawaan tidak bisa dihapus. Daftarnya diisi `scripts/import_checklist_builtin_items.py` (JSON, dicocokkan lewat `display_code`, item yang hilang dari berkas dinonaktifkan, `--dry-run`); sampai daftar Tim 1 diimpor, tabel ini kosong.
- **Item buatan ROCAN** wajib punya `section` dan `method`, dengan `method` hanya `llm`/`llm_rag`. `executor` selalu `app`; `team1_lapis_a` dan `reference_table` ditolak.

`GET /checklists/{id}` dan paginasi `GET /checklists` tersedia. `item_id` unik di kedua screening (termasuk screening tersimpan yang tidak dikirim). Pelanggaran → 422 dengan satu pesan teks yang menyebut semua item bermasalah. Daftar kosong `[]` dan field body yang tidak dikenal → 422. Baris versi dikunci (`FOR UPDATE`) selama `PUT`, sehingga dua penyimpanan sebagian yang bersamaan tidak saling menimpa.

### Checklist per item — `/api/v1/checklist/items` (`rocan`, kontrak §3.7.1)

Dipakai halaman Checklist berbentuk tabel. `GET` (semua item checklist yang berlaku + `missing`), `GET /{item_id}`, `POST`, `PUT /{item_id}`, `PATCH /{item_id}/status`. Tidak ada hapus; item dinonaktifkan. Item selalu disimpan dan ditampilkan urut kode; kode unik di satu checklist.
- Versi dikelola otomatis: salin saat diubah bila versi sudah dipakai review, aktif otomatis saat lengkap, dan 409 bila checklist aktif akan menjadi tidak lengkap.
- Item memuat `applies_to` (`tor`/`rab`/`tor_rab`); untuk pemeriksaan bawaan dari kolom tabel (migration `0006`).
- Kategorisasi bukan lagi item checklist (`categorization` → 422); item kategorisasi versi lama disembunyikan dan tetap tersimpan.

Kode: `api/checklist_items.py`, `services/checklist_service.py` (bagian "Kelola per item"). Tes: `tests/integration/test_checklist_items.py`.

### Kategori — `/api/v1/categories` (kontrak §3.7.2)

Semua peran dapat membaca katalog. ROCAN dapat menambah, mengubah, dan menonaktifkan kategori. RO Non-Strategis selalu aktif dan tampil terakhir. Kode tampilan dapat bergeser, sementara pengenal kategori yang tersimpan tetap sama.

**Urutan (migration `0018`):** `PUT /api/v1/categories/order` (ROCAN) dengan `{"codes": [...]}` = semua kategori selain RO Non-Strategis tepat satu kali, dari nomor terkecil (selain itu 422). Nomor tampilan K1, K2, … = posisi; isinya yang berpindah. Urutan juga urutan pengecekan kategori untuk review yang dimulai sesudahnya. Kategori baru masuk di akhir sebelum cadangan. Setiap pengajuan menyimpan nomor dan nama semua kategori saat dikirim (`ReviewRequestResponse.category_snapshot`: `{kode: {display_code, name}}`; pengajuan lama diisi urutan saat migration), sehingga tampilannya tidak berubah bila urutan atau nama diubah kemudian.

Screening 2 menggunakan salinan katalog per run. Evaluator baru memilih RO Non-Strategis setelah semua kategori aktif lain dinyatakan tidak memenuhi kriteria. Jalur review penuh masih membutuhkan ekstraksi TOR/RAB, pemetaan bagian, retrieval, dan konfigurasi layanan model.

Kode tersedia di `api/categories.py`, `services/category_service.py`, dan `services/review/kategorisasi.py`. **Pengecekan kategori (`kategori-s2-exp05`, adapter `tor-screen2` lewat `LLM_TEAM_B_CATEGORY_MODEL`, kosong = `LLM_TEAM_B_MODEL`):** satu inference per jendela TOR menilai semua kategori strategis sekaligus. Pesan dirakit `prompt_v84.msgs_s2` (`TOR <kode RO>` / `KATEGORI (urut):` baris `<nomor tampilan> <nama>: <ciri digabung "; ">. Contoh: <contoh RO>` / `SISA: <kategori cadangan>` / `BUKAN CIRI: …` / [`JENDELA i/k`] / bukti `T*` seluruh TOR lalu dokumen acuan `R*` jenis setiap kategori), system prompt `SYSTEM_S2` dari `services/review/llm_config.json` (EXP05, salinan persis file Tim B yang dipakai melatih adapter `allscreen`; dibaca `services/review/llm_config.py`). Baris `SISA` memuat ciri dan contoh kategori cadangan seperti data latih. Baris aturan per kategori di system prompt (mis. "- K1 ada bila ...", baris Program Dukungan Manajemen) melekat ke kategori latihnya (kode tersimpan dan nama di `s2_kategori`), bukan ke nomor: `kategorisasi.system_prompt` mengganti kodenya dengan nomor tampilan sekarang, menyusun baris aturan urut K1..Kn mengikuti urutan ROCAN, dan membuang aturan (baris, atau klausa di baris Program Dukungan Manajemen) untuk kategori yang nonaktif atau sudah diganti nama. Kategori baru tidak punya aturan; cirinya hanya dari isian ROCAN. Rentang "K1-K3" di ciri kategori cadangan ditulis ulang di prompt menjadi K1 sampai nomor kategori strategis terakhir (mis. "K1-K4" bila ada empat). Dengan kategori dan urutan default, system prompt sama persis dengan `llm_config.json`. Jawaban `{"ciri":{"<kode>":{"ada","bukti"}},"alasan","kategori"}` dipaksa skema JSON; bukti hanya `T*` dan diperiksa seperti bukti Screening 1, dan `ada=true` tanpa bukti TOR yang lolos membuat pengecekan "Terjadi Kesalahan". Kategori akhir diputuskan kode (bukan `kategori` dari model): kategori pertama dalam urutan yang cirinya ada di salah satu jendela (OR), selain itu kategori cadangan; jendela berhenti begitu kategori pertama terbukti. Hasil menyimpan `checked` (kode, nomor tampilan, lolos, alasan berupa kutipan bukti) untuk tampilan per kategori di Verifikasi; `provenance.llm.kategorisasi` mencatat `percobaan` per jendela (`S2` atau `jendela i/k`) dan `dinilai`. Isian kategori (migration `0019`) mengikuti baris kategori prompt Screening 2 adapter Tim B (`<nama>: <ciri>. Contoh: <contoh>`): nama, ciri (`traits`, daftar teks), contoh RO (`example`), jenis dokumen acuan (`reference_types`), dan penjelasan untuk Satker (`description`, tidak dibaca AI). Pertanyaan untuk AI, bagian TOR yang dibaca, serta keterangan dan referensi per ciri dihapus; kriteria lama dipecah pada " / " menjadi ciri, keterangannya digabung menjadi contoh RO (backup tabel `categories` dengan `pg_dump` sebelum upgrade; downgrade tidak mengembalikan isi lama persis). Kategorisasi membaca seluruh TOR (per jendela). Pencarian acuan Screening 2 memakai mesin Tim B dengan konfigurasi yang dibentuk dari data itu (`references.screening2_checklists`, bagian TOR Identitas RO/sampul, Latar Belakang, dan Gambaran Umum). Opsi bagian TOR baru `rincian_output` (Identitas RO/sampul). **Halaman bukti (review baru):** `extract()` menyertakan `tor_halaman`; `TorDocument.page_of` mencari halaman kutipan secara bertingkat: bukti berlabel (nilai sependek apa pun tepat sesudah labelnya, paling jauh 80 huruf/angka), persis (spasi, huruf besar/kecil, dan tanda markdown diabaikan), huruf dan angka saja (kata terpecah, pemenggalan, tanda baca), lalu potongan kutipan terpanjang minimal 24 huruf; kutipan tanpa label minimal 8 karakter. Halaman ini hanya petunjuk awal: penampil PDF (`pdfHighlight.ts`) mencari dengan tingkat yang sama di seluruh PDF asli, membuka halaman dengan kecocokan terbaik, dan menyorotnya (sebagian kutipan atau hanya label diberi catatan). Tombol bukti "Lihat di dokumen" muncul juga tanpa halaman dari backend. Halaman dipasang pada kutipan LLM Tim A, bukti pemeriksaan aturan Tim A (RAB dari pohon anggaran), bukti pengecekan kategori, dan bukti LLM Tim B. **LLM Tim B (format pesan v8.4):** pesan dirakit `services/review/prompt_v84.py`; system prompt serta pertanyaan dan syarat lolos butir bawaan dari profil prompt adapter (`services/review/prompt_profiles`, `LLM_TEAM_B_PROMPT`: `auto` mengikuti `LLM_TEAM_B_MODEL`): `exp05` = `llm_config.json` (EXP05, `s1_checklist`) untuk `allscreen`, `exp06` = `prompt_profiles/llm_config_exp06.json` (EXP06; sama dengan EXP05 kecuali syarat lolos II.A.1 yang mencocokkan TOR dengan dokumen acuan R*) untuk `allscreen7des`, `v84` = `prompt_profiles/tor_screen1_v84.json` (prompt sebelum allscreen) untuk `tor-screen1`; nama model lain memakai `exp05` dan provenance `llm.tim_b` diberi `catatan`; `prompt_version` = `tim-b-<profil>`. Format pesan: `TOR <kode RO>` / `CHECKLIST <kode>[-<aspek>]: <pertanyaan>` / `SYARAT LOLOS: …` / [`JENDELA i/k: …`] / bukti `<e id="T1" s="<bagian>"[ t="tabel"]>…</e>` lalu dokumen acuan `<e id="R1" s="<dokumen>" h="<halaman>"><bagian>: …</e>`. Potongan bukti paling panjang 1.200 karakter, judul bagian hanya di atribut `s`, tabel dipotong terpisah dari teks. RAB dikirim sebagai potongan `T` bertanda tabel (`s="RAB"`), karena `R` dipakai dokumen acuan. TOR dan RAB lebih dari 8.000 karakter dipecah per jendela (satu inference per jendela, nomor bukti diulang per jendela, dokumen acuan di setiap jendela); aspek lolos bila salah satu jendela lolos (OR). Jawaban `{"bukti":[{"id","bagian","isi"}],"alasan","lolos","saran"}`. Butir bawaan Tim B (`CHECKLISTS_SCREENING1`) dinilai satu inference per query (`services/review/tim_b_aspects.py`): II.B.1 (5W+1H) enam aspek yang di-AND-kan, II.A.1 dan II.B.2 satu. Bagian TOR per aspek dicari dari kata kunci judul di nilai query; bila tidak satu pun ditemukan, aspek langsung tidak lolos tanpa LLM dengan alasan bagian yang tidak ada. Hasil butir banyak aspek menyimpan `aspects` (kode, lolos, alasan) untuk tampilan ringkas, dan buktinya diberi `aspect`. Item tambahan ROCAN satu inference: pertanyaan dari *Pertanyaan pemeriksaan*, syarat lolos dari *Kriteria lolos*. `isi` yang persis ada di bukti disimpan sebagai `quote` dan menentukan halaman; bila tidak persis, disimpan sebagai `summary` dengan halaman awal bagiannya. Pertanyaan dan syarat lolos per aspek butir bawaan = `s1_checklist` llm_config.json, jangan diubah tanpa retrain; ganti file itu dari Tim B. Item tambahan ROCAN (di luar llm_config dan bukan IV.A.1) mendapat baris `Bukti:` sesudah syarat lolos agar kata yang sama di konteks lain tidak dianggap bukti. Pengaturan bawaan `LLM_MAX_TOKENS=2048` dan `LLM_TIMEOUT_SECONDS=180` mengikuti `generation` llm_config; `RAG_TOP_K` tetap 5 (R* = top 5 acuan). Migration `0021` mengisi ciri dan contoh kategori K1-K4 (yang kode dan namanya masih sama) dengan teks `s2_kategori` llm_config, sehingga baris KATEGORI prompt sama persis dengan data latih; ROCAN tetap bisa mengubah atau menambah kategori. **Pengulangan dan jejak jawaban:** hanya panggilan LLM yang gagal karena gangguan sementara (waktu habis, koneksi, 429, 5xx, jawaban kosong) yang diulang, sampai 4 percobaan dengan prompt yang sama (`services/llm/retry.py`). Jawaban yang tidak bisa dipakai (bukan JSON, kunci kurang, lolos tanpa bukti TOR yang lolos, butir Tim A yang tidak dijawab sah) dan galat 4xx lain (mis. 400 karena prompt melebihi konteks) tidak diulang; pesan galat memuat kode HTTP dan pesan singkat dari server LLM. Jawaban mentah setiap percobaan (dipotong 6.000 karakter), masalahnya, dan bukti Tim B yang dibuang beserta alasannya disimpan di `provenance.llm.jawaban` (kunci: kode aspek Tim B, mis. `II.B.1-WHEN`, atau `Tim A <bagian>`) dan `provenance.llm.kategorisasi.percobaan`. `scripts/replay_llm.py <id-pengajuan> <kode>` memutar ulang satu item dari ekstraksi tersimpan run terakhir dan mencetak prompt, jawaban mentah, dan bukti yang dibuang tanpa menyimpan apa pun. **Pemeriksaan bukti Tim B:** bukti dengan `isi` yang persis ada di isinya diterima walaupun `bagian`-nya berbeda; bila tidak persis, `bagian` diterima bila sama dengan judul/jalur bagian atau tertulis di judul, jalur bagian acuan, atau isi bukti (minimal 4 karakter, mis. sub-judul "Dasar Hukum" di dalam Latar Belakang); angka boleh berasal dari judul dan jalur bagian dokumen acuan. Bagian TOR sebelum judul pertama yang tidak punya judul dokumen diberi nama "Awal dokumen", bukan nama berkas sementara.

**Isi checklist klien:** `scripts/import_checklist.py [--username <rocan>] [--dry-run] [--replace]`.
- Isinya tertulis di skrip (`AI_ITEMS`, `BUILTIN_ITEMS`, `CATEGORY_CRITERIA`, `CATEGORY_DESCRIPTIONS`), disalin dari workbook klien; tidak membaca berkas. `--username` boleh dilewati bila hanya ada satu ROCAN aktif.
  - Bagian I dan III menjadi item AI (`llm`); II menjadi `llm_rag`; IV.A menjadi `tor_rab_alignment` (`llm`).
  - IV.B/IV.C (lookup) dan IV.D (aturan) menjadi pemeriksaan bawaan.
  - Kriteria dan deskripsi K1–K4 mengisi tabel `categories`; kategori yang sudah berisi dilewati.
- Isi diperiksa dengan schema API sebelum menyentuh database (`build_plan`), lalu dimasukkan lewat aturan yang sama dengan halaman tabel; aman diulang.
- `--replace`: item Screening 1 yang bukan dari skrip dinonaktifkan dan isi kategori diganti, setelah item skrip ditambahkan, sehingga checklist aktif tidak sempat kosong.
- Pemeriksaan bawaan yang baru ditambahkan ke checklist yang berlaku lewat `checklist_service.add_new_builtin_items`, tanpa membuat versi baru bila tidak ada yang baru.
- Logika impor pemeriksaan bawaan ada di `services/checklist_builtin_service.py`, dipakai juga skrip JSON.
- Tabel acuan boleh `lookup` atau `rule`.
- Tes: `tests/integration/test_import_checklist.py`.

### Dokumen acuan — `/api/v1/reference-documents` (`rocan`)

| Method & path | Input | Output |
|---|---|---|
| `POST /api/v1/reference-documents` | multipart `file` (.pdf/.docx/.xlsx, maks 100 MB), `title`, `doc_type` (`categories.py`), `validity`, `number?`, `effective_year?` | 202 `ReferenceDocument` `pending` + task Celery `reference_document.ingest`; checksum sama → 409 `{detail, id}`; antrean mati → 503 |
| `GET /api/v1/reference-documents` | `?status=&doc_type=&validity=` | `ReferenceDocument[]` terbaru dulu |
| `GET /api/v1/reference-documents/{id}` | — | `ReferenceDocument`; 404 |
| `PUT /api/v1/reference-documents/{id}` | JSON `{title, doc_type, validity, number?, effective_year?}` | 200; ubah metadata (kontrak §3.8). `pending`/`processing` → 409; label Qdrant diperbarui untuk `active`/`inactive` (gagal → 503); judul/tahun berubah → `needs_reingest: true`; jenis ke/dari `sbm_bas` → dokumen `active` di-ingest ulang, `inactive` → 409 |
| `POST /api/v1/reference-documents/{id}/reingest` | — | 202 `pending`, `needs_reingest: false`; hanya dari `active`/`failed`, lainnya 409 |
| `POST /api/v1/reference-documents/{id}/deactivate` | — | 200 `inactive`; hanya dari `active`; payload Qdrant ikut diubah (Qdrant gagal → 503) |
| `POST /api/v1/reference-documents/{id}/activate` | — | 200 `active`; hanya dari `inactive` |
| `DELETE /api/v1/reference-documents/{id}` | — | 204; hanya dari `failed`, lainnya 409; chunk Qdrant, baris, dan berkas ikut dihapus (Qdrant gagal → 503) |

Bila proses worker mati saat memproses dokumen, dokumen ditandai `failed` dengan `error_message` yang menyebut alasannya: `WorkerLostError`, biasanya kehabisan memori (`WORKER_MEMORY_LIMIT`). Dokumen yang tertinggal `processing` saat worker menyala ulang (deploy) juga ditandai `failed`. Keduanya bisa diulang lewat `reingest`. Kode ada di `app/tasks/ingestion_task.py`.

### Health dan dokumentasi

| Path | Keterangan |
|---|---|
| `GET /api/v1/health`, `GET /health` | Liveness `{status, app, version}`; `/health` alias tanpa versi |
| `GET /api/v1/health/ready`, `GET /health/ready` | Readiness `{status, checks}`: PostgreSQL/Redis gagal → 503 `down`; Qdrant/Docling gagal → 200 `degraded`; Tim 1 selalu `unknown` |
| `GET /api/v1/docs` | Swagger UI bawaan FastAPI (mati bila `ENABLE_API_DOCS=false`, yang dipakai di produksi) |
| `GET /api/v1/redoc` | ReDoc bawaan FastAPI |
| `GET /api/v1/openapi.json` | Schema OpenAPI, dihasilkan otomatis dari router |

## 4. Kode yang ada tetapi belum aktif

- `backend/app/services/retrieval/` - retrieval dari koleksi Qdrant: Screening 1 dipanggil tahap `retrieval` untuk item `llm_rag`, Screening 2 dipanggil tahap `categorization`
- `backend/app/services/embedding.py` - embedding service; dipakai retrieval dan ingestion dokumen acuan
- `backend/app/services/review/` - `documents.py` (adapter ekstraksi TOR/RAB, `parse_extraction`), `sections.py` (bagian TOR dan sinonim), `format.py` (Lapis A), `substansi.py` (pembagi ke Tim A/Tim B), `tim_a.py` (LLM Tim A untuk I.M-I.R), `references.py` (pencarian dokumen acuan), `tim_b.py` (LLM Tim B untuk item `llm` dan `llm_rag` buatan ROCAN), dan `services/llm/` (klien LLM kompatibel OpenAI, diatur lewat `LLM_TEAM_A_*`/`LLM_TEAM_B_*`). Dipanggil orkestrator; `kategorisasi.py` memakai klien Tim B yang sama (`LLM_TEAM_B_*`)
- `backend/app/services/ingestion_tor_rab/` - `extract()` memanggil kode Tim A (`backend/third_party/tima`, lihat `PROVENANCE.md`) lewat `tima.py`: ekstraksi TOR dan RAB dari PDF dan `format_check` dari pemeriksaan aturan Tim A. Kalimat baku Tim A diterjemahkan ("Kriteria I.A.1 terpenuhi. Field TOR ditemukan…" menjadi "Informasi ini ditemukan di TOR.", kode isian seperti `I.N` menjadi labelnya), dan `bagian` bukti berisi nama yang dapat dibaca: label isian TOR menurut kode butirnya sendiri (`KEY_RULES` Tim A), nama kunci RAB yang dirapikan (`satuan_ukur` menjadi "Satuan Ukur"), atau baris anggaran (`$.struktur[...]` menjadi "Akun 524111"); `json_path` mentah tidak pernah ditampilkan. Hanya berlaku untuk review baru. `index()` masih stub (tidak dipanggil, K-27)
- Tahap `reference_table_check` - membaca IV.B (BAS), IV.C (SBM), IV.D (batas biaya pendukung 30%) dari `format_check` hasil pemeriksaan aturan Tim A; `MANUAL` dari Tim A menjadi `Terjadi Kesalahan pada proses` dengan alasannya. Retrieval dokumen acuan berjalan untuk item `llm_rag` (query dari bagian TOR terpilih, jenis dokumen pilihan ROCAN); pencarian yang tidak menghasilkan potongan bukan error (item dinilai dari bukti TOR dan tercatat di `provenance.retrieval`); item `llm_rag` hanya menjadi error bila pencariannya gagal

### Pipeline review

Kode: `services/review_trigger.py` (membuat run dan mengirim ke antrean `review`), `services/review_orchestrator.py` (T1–T8), `tasks/review_task.py`. Tes: `tests/integration/test_review_trigger.py`, `test_review_orchestrator.py`.

- Ekstraksi gagal → pengajuan `gagal`, tahap lain `dilewati`. Tahap penilaian gagal → hanya item miliknya yang `Terjadi Kesalahan pada proses`; tahap yang bergantung padanya (`retrieval` ← `sectioning`; `substance_assessment` ← `sectioning`, `retrieval`; `categorization` ← `retrieval`) ikut `dilewati`.
- Agregasi menghasilkan tepat satu `ResultItem` per item Screening 1 (Property 2). Hasil duplikat, milik tahap lain, atau berstatus tidak sah diabaikan dan dicatat di log.
- Item buatan ROCAN (`llm`/`llm_rag`) selalu masuk `substance_assessment`, termasuk item format. Item bawaan Tim 1 yang dinonaktifkan tidak diperiksa dan tidak masuk hasil. Hanya data lama (`method = manual`, atau format `rule` tanpa Lapis A) yang masih berakhir "Belum ada tahap pipeline yang memeriksa item ini".
- Tugas yang terantar dua kali, atau run lama setelah ada run baru, tidak dijalankan ulang.
- Worker mati di tengah review (`tasks/review_task.py`, pola yang sama dengan `ingestion_task.py`):
  - Proses dibunuh, mis. OOM: sinyal `task_failure` dengan `WorkerLostError` menggagalkan run itu.
  - Worker menyala ulang (deploy/crash): `worker_ready` menggagalkan run yang punya tahap `berjalan`.
  - Run yang masih antre (semua tahap `menunggu`) dan run lama yang sudah digantikan tidak disentuh.
  - Pengajuan menjadi `gagal`, jadi ROCAN dapat `retry-review`.
  - Mengasumsikan satu worker review (`--concurrency=1`).
  - Tes: `tests/integration/test_review_interrupted.py`.
- Belum ditangani: pengajuan `menunggu_review` (tanpa checklist aktif saat submit) tidak dipicu ulang setelah checklist diaktifkan; tugas yang hilang dari antrean sebelum tahap pertama dimulai tanpa worker mati (tidak ada batas waktu).

### Harness uji lokal (tanpa model)

- `scripts/fake_llm_server.py` meniru endpoint OpenAI-compatible untuk Tim A/B (mode `ok`, `bad_json`, `empty`, `http_error`, `slow`). `docker-compose.e2e.yml` menjalankannya.
- `DEV_EXTRACTION_DIR` (kosong = mati): bila diisi, `run_extraction` membaca hasil ekstraksi dari berkas JSON di folder itu, bukan memanggil `extract()`. Hanya untuk uji lokal.
- Panduan: `docs/dev/e2e-tanpa-model.md`. Tes: `tests/test_fake_llm.py`.

## 5. Aturan pemeliharaan

Perbarui dokumen ini setiap kali satu grup endpoint selesai dimigrasikan ke kontrak dan lulus tes. Cantumkan tanggal dan hasil tes.
