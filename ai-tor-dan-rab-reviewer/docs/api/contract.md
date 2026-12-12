# Kontrak API — Sistem Review TOR dan RAB

| Atribut | Nilai |
|---|---|
| Versi | 2.1 (draft, selaras PRD v2; Tim 1 jadi modul in-repo, review otomatis) |
| Tanggal | 1 November 2026 |
| Acuan produk | [`docs/prd.md`](../prd.md) |
| Acuan spesifikasi | `.kiro/specs/tor-rab-review-system/` (requirements, design, tasks) |
| Status implementasi | Lihat [`runtime-status.md`](runtime-status.md). Runtime saat ini **belum** memakai kontrak ini. |
| Menggantikan | `docs/archive/api-contract-draft-v1.md`, `docs/archive/api-route-inventory.md`, `docs/archive/team1-review-request-contract.md` |

Kontrak ini mengatur tiga antarmuka:

1. **API publik aplikasi** (§3) — dipakai frontend; prefix `/api/v1`.
2. **Modul ingestion TOR/RAB Tim 1** (§4) — kode Tim 1 di dalam repo (`backend/app/services/ingestion_tor_rab/`); backend memanggil fungsi `extract()` langsung, bukan via HTTP.
3. **API Docling kampus** (§5) — disediakan BTD UGM, dipanggil worker aplikasi.

Penanda status per endpoint:

- **Ada** — route sudah ada di runtime pada path lama `/api/...` dengan perilaku setara; cukup dimigrasikan ke `/api/v1`.
- **Ubah** — route ada di runtime, tetapi request/response harus diubah mengikuti kontrak ini.
- **Baru** — belum ada di runtime.
- **[Usulan]** — rancangan Tim 2 yang belum disepakati pihak terkait; boleh berubah tanpa mengubah keputusan produk.
- **[OQ-nn]** — merujuk pertanyaan terbuka di PRD §17.

---

## 1. Konvensi Umum

| Topik | Aturan |
|---|---|
| Prefix | Seluruh endpoint publik di bawah `/api/v1` (PRD K-22). Alias tanpa versi hanya untuk health probe internal (`/health`). |
| Format | JSON UTF-8. Upload memakai `multipart/form-data`. |
| Autentikasi | `Authorization: Bearer <access_token>` untuk endpoint terproteksi. |
| Peran | `super_admin`, `rocan`, `satker`. |
| Identitas | Identitas pengguna diambil dari token, tidak pernah dari body (`satker_id`, `reviewer_id`, dan sejenisnya tidak diterima dari client). |
| Waktu | RFC 3339 dengan zona waktu. |
| ID | UUID untuk entitas aplikasi. Kode anggaran (Program/Kegiatan/KRO/RO/Unit) selalu **string**; nol di depan tidak boleh hilang. |
| Error | Bentuk FastAPI: `{"detail": "<pesan Bahasa Indonesia>"}` atau `{"detail": [ ... ]}` untuk validasi (422). Tidak ada envelope `success/data/meta`. |
| Paginasi | Endpoint daftar menerima `limit` (default 50, maks 200) dan `offset`; total sebelum dipotong dikirim di header `X-Total-Count` (diizinkan dibaca browser lewat `Access-Control-Expose-Headers`). Body tetap array. Urutan dibuat unik agar halaman tidak tumpang tindih. Sudah berlaku di `GET /review-requests`, `GET /users`, `GET /checklists`, `GET /reference-documents`, dan `GET /master-data/rows`. |
| Path file | Path storage internal tidak pernah dikirim ke client. Berkas diunduh melalui endpoint unduh yang memeriksa hak akses. |
| Ownership | Satker hanya dapat mengakses pengajuan miliknya. Akses ke pengajuan Satker lain mengembalikan **404** (bukan 403) agar keberadaan record tidak bocor. **[Usulan]** |

### 1.1 Kode status HTTP

| Kode | Pemakaian |
|---|---|
| 200 / 201 / 202 / 204 | Sukses / dibuat / diterima untuk proses asinkron / tanpa isi. |
| 401 | Token tidak ada, tidak valid, atau kedaluwarsa. |
| 403 | Peran tidak diizinkan. |
| 404 | Tidak ditemukan atau bukan milik pengguna (lihat Ownership). |
| 409 | Konflik status/versi: duplikat, transisi status tidak valid, revisi kedaluwarsa. |
| 413 | Berkas melebihi batas ukuran. |
| 422 | Validasi gagal (format, field wajib, kombinasi Master RO tidak valid). |
| 503 | Dependensi wajib (mis. Redis untuk sesi) tidak tersedia. |

---

## 2. Kosakata (enum)

Empat domain status berikut **tidak boleh** digabung menjadi satu enum.

| Domain | Nilai |
|---|---|
| Status pengajuan (`ReviewRequestStatus`) | `menunggu_review`, `dalam_proses`, `siap_diverifikasi`, `selesai_revisi`, `selesai_disetujui`, `gagal` |
| Status hasil per item | `Sesuai`, `Tidak Sesuai atau perlu revisi`, `Terjadi Kesalahan pada proses` |
| Kategori (klaim Satker, rekomendasi Screening 2, kategori final) | `K1` RO Wajib, `K2` RO Prioritas Strategis, `K3` RO Strategis/Diskresioner, `K4` RO Non-Strategis |
| Status tahap pipeline | `menunggu`, `berjalan`, `selesai`, `gagal`, `dilewati` **[Usulan]** |

Enum pendukung:

| Enum | Nilai |
|---|---|
| `role` | `super_admin`, `rocan`, `satker` |
| `pipeline_stage` | `extraction`, `format_check`, `sectioning`, `reference_table_check`, `retrieval`, `substance_assessment`, `categorization`, `aggregation` (PRD §7.4 T1–T8) |
| `extraction_path` | `team1`, `docling_fallback` |
| `inspection_type` | `format_completeness`, `substance`, `tor_rab_alignment`, `reference_table`, `categorization` |
| `check_method` | `rule`, `lookup` (item bawaan Tim A); `llm` juga untuk item bawaan I.M-I.R (LLM Tim A); `llm_rag`, `llm` (item buatan ROCAN, LLM Tim B). `manual` tidak dipakai lagi; hanya ada di data lama. |
| `check_executor` | `team1_lapis_a`, `app` |
| `reference_document_status` | `pending`, `processing`, `active`, `failed`, `inactive` |
| `reference_table_type` | `bas`, `sbm` |
| `version_status` (dataset Master RO) | `draft`, `active`, `superseded` |

---

## 3. API Publik Aplikasi (`/api/v1`)

### 3.1 Autentikasi

| Status | Method & path | Akses | Request | Respons |
|---|---|---|---|---|
| Ada | `POST /auth/login` | Publik | `{"username": "string", "password": "string"}` | 200 `TokenResponse` `{access_token, refresh_token, token_type: "bearer", expires_in}`. Gagal (termasuk username salah format) → 401 `"Username atau kata sandi tidak valid"`. Username dicocokkan tanpa membedakan huruf besar/kecil; spasi di awal/akhir diabaikan; kata sandi tidak diubah. Username > 100 atau kata sandi > 128 karakter → 422. **Batas percobaan:** setelah 5 kali gagal untuk username yang sama (huruf besar/kecil dan spasi diabaikan, termasuk username yang tidak terdaftar) → 429 `"Terlalu banyak percobaan login yang gagal. Coba lagi dalam N menit."` dengan header `Retry-After` (detik), sampai 15 menit sejak kegagalan pertama; berlaku juga untuk kata sandi yang benar. Login berhasil mengosongkan hitungan. Batas diatur lewat `LOGIN_MAX_FAILED_ATTEMPTS` dan `LOGIN_LOCKOUT_MINUTES`. Klaim access token: `sub`, `username`, `role`. |
| Ada | `POST /auth/refresh` | Publik + refresh token | `{"refresh_token": "string"}` | 200 `TokenResponse`; refresh token dirotasi. Tidak valid → 401; Redis gagal → 503. |
| Ada | `POST /auth/logout` | Publik + refresh token | `{"refresh_token": "string"}` | 200 `{"message": "string"}`; sesi refresh dicabut. Access token tetap berlaku sampai kedaluwarsa. |
| Baru | `GET /auth/me` | Bearer | — | 200 `UserResponse` milik pengguna aktif (dipakai frontend untuk menu per peran dan unit Satker). |
| Baru | `POST /auth/change-password` | Bearer (semua peran) | `{"current_password": "string", "new_password": "string"}`; `new_password` 8–128 karakter. | 200 `TokenResponse` baru. Semua sesi refresh pengguna dicabut lebih dulu (perangkat lain keluar saat access token-nya kedaluwarsa), lalu sesi pemanggil diganti token baru. Kata sandi saat ini salah → 400 `"Kata sandi saat ini salah"`; panjang tidak sesuai atau sama dengan kata sandi lama → 422; Redis gagal → 503 dan kata sandi tidak diubah (K-30). |

**Username** (keputusan 14 Nov 2026, menggantikan NIP): hanya huruf dan angka (`A–Z`, `a–z`, `0–9`), 3–30 karakter. Unik **tanpa membedakan huruf besar/kecil** (`Admin01` dan `admin01` tidak bisa keduanya ada) dan disimpan/ditampilkan sesuai ketikan. Spasi di awal/akhir dibuang saat membuat, mengubah, dan login. Pelanggaran format → 422 `"Username hanya boleh huruf dan angka (3–30 karakter)"`; username sudah dipakai → 409 `"Username sudah dipakai"`. Database menjaga keduanya (index unik `lower(username)` dan `CHECK` format). NIP tidak dipakai lagi; NIP lama otomatis menjadi username (migration `0004`).

Token disimpan di **localStorage** (MVP). Access token: 30 menit; refresh token: 7 hari, dirotasi tiap refresh. Upgrade ke httpOnly cookie dipertimbangkan Fase 2.

### 3.2 Manajemen akun (Super Admin)

`UserResponse`:

```json
{
  "id": "uuid",
  "username": "string",
  "role": "super_admin|rocan|satker",
  "is_active": true,
  "unit_eselon1": {"code": "string", "name": "string"},
  "unit_eselon2": {"code": "string", "name": "string"},
  "created_at": "RFC3339",
  "updated_at": "RFC3339"
}
```

`unit_eselon1` dan `unit_eselon2` bernilai `null` untuk peran selain `satker`.

| Status | Method & path | Akses | Request | Respons |
|---|---|---|---|---|
| Ubah | `POST /users` | `super_admin` | `{username, password, role, unit_eselon1_code?, unit_eselon2_code?}`. Akun tidak punya nama dan email (dihapus di migration `0008`). Password 8–128 karakter. Untuk `role=satker`, kedua kode unit **wajib** dan pasangan Eselon I + II harus ada di daftar satuan kerja (§3.3.4); nama unit diambil dari daftar, nama yang dikirim diabaikan. Pada `PUT`, pemeriksaan ini hanya berlaku bila unit atau peran berubah. | 201 `UserResponse`. Username sudah dipakai → 409. Kode unit kosong → 422 `"Akun Satker wajib memiliki kode Unit Eselon I dan II"`; pasangan tidak ada di daftar → 422 `"Unit Eselon I {e1} / Eselon II {e2} tidak ditemukan di daftar satuan kerja"`. |
| Ada | `GET /users?role=` | `super_admin` | Query `role` opsional | 200 `UserResponse[]` |
| Ubah | `PUT /users/{user_id}` | `super_admin` | Subset field `POST /users` + `is_active?`. `password` mengganti kata sandi. | 200 `UserResponse`; 404/409/422. Penonaktifan mencabut seluruh sesi. Perubahan unit tidak mengubah snapshot unit pada pengajuan lama (PRD FR-USR-04). |
| Ada | `DELETE /users/{user_id}` | `super_admin` | — | 204; soft-deactivate + cabut sesi. |
| Ada | `DELETE /users/{user_id}?permanent=true` | `super_admin` | - | 204; akun dihapus permanen dan sesinya dicabut. Akun sendiri → 409; akun yang sudah punya pengajuan atau riwayat lain → 409 (nonaktifkan saja). |

Satker tidak dapat mengubah unitnya sendiri (PRD K-05).

### 3.3 Master RO (master pilihan dropdown pengajuan)

Master RO adalah master data pilihan dropdown saat Satker mengajukan program: hierarki Program → Kegiatan → KRO → RO beserta satu Unit Eselon I/II, disimpan per tahun anggaran (PRD K-14, §8.3). **Keputusan 14 Nov 2026:** Master RO diisi **manual per baris oleh ROCAN lewat form** (tanpa impor file RENJA) dan disimpan dalam satu tabel `master_ro_rows` (migration `0003`). Baris baru **tersembunyi** sampai diaktifkan; hanya baris aktif yang tampil di dropdown. Data awal diisi lewat skrip seed.

#### 3.3.1 Bentuk data

`CodeLabel`: `{"code": "string", "name": "string"}`.

Kode dan nama diisi **terpisah** di form (mis. code `059.GH`, name `Program Komunikasi Publik dan Media`); spasi di awal/akhir dibuang.

`MasterRORow`:

```json
{
  "id": "uuid",
  "fiscal_year": 2026,
  "program": {"code": "059.GH", "name": "Program Komunikasi Publik dan Media"},
  "activity": {"code": "4511", "name": "..."},
  "kro": {"code": "PBM", "name": "..."},
  "ro": {"code": "001", "name": "..."},
  "unit_eselon1": {"code": "string", "name": "string"},
  "unit_eselon2": {"code": "string", "name": "string"}
}
```

Karena kode KRO dan RO hanya unik di dalam induknya (PRD FR-MRO-04), setiap endpoint cascading menerima **seluruh** kode induk, bukan hanya induk langsung.

#### 3.3.2 Endpoint baca (dropdown)

Untuk `satker`, semua hasil **otomatis difilter** berdasarkan unit akun (PRD K-05), yaitu **pasangan** `unit_eselon1_code` + `unit_eselon2_code`. Kode Eselon II hanya unik di dalam Eselon I-nya (di RENJA 2026 kode `12` dipakai dua unit berbeda), sehingga mencocokkan Eselon II saja tidak cukup. Filter dilakukan pada level baris, sehingga Program/Kegiatan/KRO yang muncul hanya yang memiliki minimal satu baris milik unit tersebut. Query filter unit diabaikan untuk `satker`; Satker tanpa Unit Eselon I/II → 422. `rocan` melihat semua baris dan boleh memakai query opsional `unit_eselon1_code` dan/atau `unit_eselon2_code`. Hanya baris dari dataset `active` tanpa issue yang ditampilkan.

| Status | Method & path | Akses | Query wajib | Respons 200 |
|---|---|---|---|---|
| Ada | `GET /master-data/fiscal-years` | Bearer | Query opsional `include_hidden` (hanya berlaku untuk `rocan`) | `[{"fiscal_year": 2026, "active_row_count": 161, "row_count": 180}]` — hanya tahun yang punya minimal satu baris aktif, terbaru dulu (PRD K-09). `include_hidden=true` untuk ROCAN juga memuat tahun yang semua barisnya tersembunyi (`active_row_count` 0), untuk pemilih tahun di halaman Master RO; peran lain tetap hanya tahun yang bisa diajukan. |
| Ada | `GET /master-data/programs` | `satker`, `rocan` | `fiscal_year` | `CodeLabel[]` |
| Ada | `GET /master-data/activities` | `satker`, `rocan` | `fiscal_year`, `program_code` | `CodeLabel[]` |
| Ada | `GET /master-data/kros` | `satker`, `rocan` | `fiscal_year`, `program_code`, `activity_code` | `CodeLabel[]` |
| Ada | `GET /master-data/ros` | `satker`, `rocan` | `fiscal_year`, `program_code`, `activity_code`, `kro_code` | `MasterRORow[]` — `id` baris dipakai sebagai `master_ro_row_id` saat pengajuan; Unit ditampilkan read-only. |

Tahun tanpa baris aktif → 404 `"Tahun anggaran ini belum memiliki Master RO aktif"`. Kode induk yang tidak ada → array kosong. Kode induk wajib yang tidak dikirim → 422. `super_admin` hanya boleh `fiscal-years`; dropdown Program sampai RO → 403 (unit untuk akun Satker diambil dari `GET /units`, §3.3.4). Dropdown urut kode. Bila satu kode punya nama berbeda antarbaris, dipakai nama terkecil secara alfabet.

#### 3.3.3 Kelola baris Master RO (ROCAN)

Satu RO yang dikerjakan beberapa satuan kerja disimpan sebagai **satu baris per satuan kerja** (kunci unik tahun + Program + Kegiatan + KRO + RO + Unit Eselon I/II). Tambah baris menerima beberapa satuan kerja sekaligus; ubah baris tetap satu satuan kerja.

`MasterRORowInput` (ubah baris, semua wajib):

```json
{
  "fiscal_year": 2027,
  "program": {"code": "059.GH", "name": "Program Komunikasi Publik dan Media"},
  "activity": {"code": "4511", "name": "..."},
  "kro": {"code": "PBM", "name": "..."},
  "ro": {"code": "001", "name": "..."},
  "unit_eselon1_code": "01",
  "unit_eselon2_code": "12"
}
```

Unit dikirim sebagai kode; pasangan Eselon I + II harus ada di daftar satuan kerja (§3.3.4), dan namanya diambil dari sana. Pasangan yang tidak ada → 422 `"Unit Eselon I {e1} / Eselon II {e2} tidak ditemukan di daftar satuan kerja"`.

`MasterRORowAdmin` = `MasterRORow` + `{"is_active": bool, "in_use": bool, "created_by": "uuid|null", "created_by_username": "string|null", "created_at": "RFC3339", "updated_at": "RFC3339"}`. `in_use` berarti baris sudah dipakai pengajuan.

| Status | Method & path | Akses | Request | Respons |
|---|---|---|---|---|
| Ada | `GET /master-data/rows?fiscal_year=&is_active=&q=&limit=&offset=` | `rocan` | — | 200 `MasterRORowAdmin[]` termasuk baris tersembunyi; urut tahun terbaru lalu hierarki; header `X-Total-Count`. `q` (maks. 200 karakter): kode atau nama Program, Kegiatan, KRO, RO, atau nama unit Eselon I/II, sebagian kata tanpa membedakan huruf besar/kecil (`%` dan `_` dibaca apa adanya). |
| Ada | `POST /master-data/rows` | `rocan` | `MasterRORowCreate` = `MasterRORowInput` tanpa `unit_eselon1_code`/`unit_eselon2_code`, ditambah `units`: daftar 1-100 `{unit_eselon1_code, unit_eselon2_code}` | 201 `MasterRORowAdmin[]` (satu per satuan kerja, urut seperti `units`) dengan `is_active: false`. Semua atau tidak sama sekali: satuan kerja yang tidak ada → 422, kombinasi yang sudah ada atau satuan kerja ganda → 409. |
| Ada | `PUT /master-data/rows/{row_id}` | `rocan` | `MasterRORowInput` | 200. Status aktif tidak berubah. Baris yang sudah dipakai pengajuan → 409; kombinasi kembar → 409. |
| Ada | `DELETE /master-data/rows/{row_id}` | `rocan` | — | 204. Baris yang sudah dipakai pengajuan → 409 (nonaktifkan saja). |
| Ada | `POST /master-data/rows/{row_id}/activate` | `rocan` | — | 200 `MasterRORowAdmin`; baris tampil di dropdown. |
| Ada | `POST /master-data/rows/{row_id}/deactivate` | `rocan` | — | 200 `MasterRORowAdmin`; baris disembunyikan dari dropdown. Pengajuan yang sudah memakainya tidak terpengaruh. |
| Ada | `POST /master-data/fiscal-years/{fiscal_year}/activate` | `rocan` | — | 200 `{"fiscal_year", "activated", "active_row_count"}`; semua baris tersembunyi pada tahun itu diaktifkan ("terbitkan tahun"). |
| Ada | `POST /master-data/rows/bulk-active` | `rocan` | `{active: boolean, fiscal_year?: int}` | 200 `{active, fiscal_year, changed, active_row_count, total_row_count}`; aktifkan (`true`) atau sembunyikan (`false`) semua baris satu tahun, atau semua tahun bila `fiscal_year` kosong. Hanya baris yang statusnya berbeda yang dihitung di `changed`, jadi aman diulang. Menyembunyikan baris tidak menghapus apa pun dan tidak memengaruhi pengajuan yang sudah memakainya; Satuan Kerja hanya tidak bisa memilihnya untuk pengajuan baru. Tahun di luar 2000-2100 atau field lain: 422. |

Pengajuan menyimpan snapshot kode/label dan referensi baris; mengubah atau menonaktifkan baris lain tidak mengubah pengajuan lama (PRD FR-MRO-06). Impor file RENJA (CSV/XLSX), laporan issue, dan status dataset `draft/active/superseded` **dihapus dari scope**.

#### 3.3.4 Unit kerja dan satuan kerja (ROCAN)

**Keputusan 20 Nov 2026:** unit kerja (Eselon I) dan satuan kerja (Eselon II) di bawahnya dikelola ROCAN di tabel `unit_eselon1` dan `unit_eselon2` (migration `0008`). Daftar ini sumber unit untuk akun Satker (§3.2) dan baris Master RO (§3.3.3). Keduanya menyimpan salinan kode dan nama unit; mengubah unit memperbarui salinan itu dalam transaksi yang sama, sehingga Satker tetap cocok dengan baris Master RO unitnya. Snapshot hierarki pada pengajuan yang sudah masuk tidak diubah. Migration `0008` mengisi daftar dari pasangan unit yang sudah ada di Master RO dan akun, dan menyeragamkan nama salinannya (nama terkecil secara alfabet bila satu kode punya beberapa nama). Unit tidak bisa dihapus.

`Eselon1`: `{"id": "uuid", "code": "01", "name": "Sekretariat Jenderal", "eselon2": [Eselon2]}`; `Eselon2`: `{"id": "uuid", "eselon1_id": "uuid", "code": "12", "name": "Sekretariat Dewan Pers"}`. Kode Eselon I unik; kode Eselon II unik di dalam Eselon I-nya. Spasi di awal/akhir kode dan nama dibuang.

| Status | Method & path | Akses | Request | Respons |
|---|---|---|---|---|
| Ada | `GET /units` | `rocan`, `super_admin` | — | 200 `Eselon1[]` urut kode, `eselon2` urut kode. |
| Ada | `POST /units/eselon1` | `rocan` | `{code, name}` | 201 `Eselon1`. Kode sudah dipakai → 409. |
| Ada | `PUT /units/eselon1/{id}` | `rocan` | `{code, name}` | 200 `Eselon1`. Akun Satker dan baris Master RO dengan kode lama ikut diperbarui. 404 / 409. |
| Ada | `POST /units/eselon2` | `rocan` | `{eselon1_id, code, name}` | 201 `Eselon2`. Eselon I tidak ada → 404; kode sudah dipakai di Eselon I itu → 409. |
| Ada | `PUT /units/eselon2/{id}` | `rocan` | `{eselon1_id, code, name}` | 200 `Eselon2`. Boleh pindah Eselon I. Akun Satker dan baris Master RO dengan pasangan lama ikut diperbarui. 404 / 409. |
| Ada | `DELETE /units/eselon1/{id}` | `rocan` | - | 204. Unit kerja yang masih punya satuan kerja, atau dipakai akun atau baris Master RO → 409. 404 bila tidak ada. |
| Ada | `DELETE /units/eselon2/{id}` | `rocan` | - | 204. Satuan kerja yang dipakai akun atau baris Master RO → 409. 404 bila tidak ada. |

### 3.4 Pengajuan (Review Request)

#### 3.4.1 Bentuk data

`ReviewRequestResponse`:

```json
{
  "id": "uuid",
  "owner": {"id": "uuid", "username": "string"},
  "title": "string",
  "description": "string",
  "fiscal_year": 2026,
  "master_ro_row_id": "uuid",
  "program": {"code": "string", "name": "string"},
  "activity": {"code": "string", "name": "string"},
  "kro": {"code": "string", "name": "string"},
  "ro": {"code": "string", "name": "string"},
  "unit_eselon1": {"code": "string", "name": "string"},
  "unit_eselon2": {"code": "string", "name": "string"},
  "proposal_category": "K1|K2|K3|K4",
  "documents": {
    "tor": {"filename": "string", "size_bytes": 123, "sha256": "hex"},
    "rab": {"filename": "string", "size_bytes": 123, "sha256": "hex"}
  },
  "status": "menunggu_review|dalam_proses|siap_diverifikasi|selesai_revisi|selesai_disetujui|gagal",
  "verified_without_ai": false,
  "version_number": 1,
  "parent_request_id": "uuid|null",
  "resubmission_count": 0,
  "extraction_path": "team1|docling_fallback|null",
  "submitted_at": "RFC3339",
  "updated_at": "RFC3339"
}
```

Seluruh field hierarki dan unit adalah **snapshot** saat pengajuan (PRD FR-REQ-02).

#### 3.4.2 Endpoint

| Status | Method & path | Akses | Request | Respons |
|---|---|---|---|---|
| Ubah | `POST /review-requests` | `satker` | multipart: `fiscal_year`, `master_ro_row_id`, `title`, `description`, `proposal_category`, `tor_file` (PDF), `rab_file` (PDF) | 201 `ReviewRequestResponse` berstatus `menunggu_review`; review otomatis langsung dimasukkan ke antrean (PRD K-25, lihat §3.5). |
| Ada | `GET /review-requests` | `satker` (miliknya), `rocan` (semua) | Query opsional: `status`, `fiscal_year`, `program_code`, `activity_code`, `kro_code`, `ro_code`, `proposal_category`, `submitted_from`, `submitted_to`, `q`, `limit`, `offset` | 200 `ReviewRequestResponse[]`, terbaru dulu; header `X-Total-Count`. Hanya versi terbaru tiap usulan (versi lama lewat `/versions`); filter berlaku pada versi terbaru itu. `q` (maks. 200 karakter): judul, kode atau nama RO, atau nama unit Eselon I/II dari `hierarchy_snapshot`, sebagian kata tanpa membedakan huruf besar/kecil. Filter hierarki memakai `hierarchy_snapshot` (nilai saat diajukan). `submitted_from`/`submitted_to` berupa tanggal `YYYY-MM-DD`, hari kalender **WIB**, inklusif; `submitted_from` > `submitted_to` → 422. |
| Baru | `GET /review-requests/{request_id}` | Pemilik `satker`, `rocan` | — | 200 `ReviewRequestResponse` |
| Baru | `GET /review-requests/{request_id}/documents/{kind}` | Pemilik `satker`, `rocan` | `kind` = `tor` atau `rab` | 200 `application/pdf` (stream). |
| Baru | `GET /review-requests/{request_id}/versions` | Pemilik `satker`, `rocan` | — | 200 `ReviewRequestResponse[]` — seluruh rantai versi, urut `version_number`. |
| Ubah | `POST /review-requests/{request_id}/resubmit` | Pemilik `satker` | multipart: `tor_file`, `rab_file` (wajib); `title?`, `description?`, `proposal_category?` | 201 `ReviewRequestResponse` versi baru, `menunggu_review`. Hierarki anggaran tidak dapat diubah lewat resubmisi; perubahan RO = pengajuan baru. **[Usulan]** Status induk harus `selesai_revisi` → selain itu 409. Jumlah resubmisi tidak dibatasi (PRD K-35). |

Validasi pengajuan (urutan pemeriksaan):

1. `fiscal_year` memiliki dataset `active` → selain itu 422.
2. `master_ro_row_id` ada pada dataset aktif tahun tersebut, tidak memiliki issue, dan `unit_eselon2` barisnya sama dengan unit akun → selain itu 422 (pesan tidak membocorkan baris unit lain).
3. `title` dan `description` tidak kosong (PRD K-12); `proposal_category` terdaftar dan **aktif** di halaman Kategori (§3.7.2); kategori nonaktif → 422 `"Kategori K3 sedang tidak dipakai; pilih kategori lain"`. Resubmisi boleh mempertahankan kategori lamanya walau kini nonaktif; mengganti ke kategori nonaktif → 422.
4. Berkas: ekstensi `.pdf`, MIME `application/pdf`, signature `%PDF-`, tidak kosong → selain itu 422; melebihi batas ukuran → 413.
5. Unit dan label hierarki **tidak diterima dari client**; diturunkan dari baris Master RO.

#### 3.4.3 Dashboard ringkasan (ROCAN dan Satker)

**Keputusan 21 Nov 2026** (rancangan: `docs/superpowers/specs/2026-11-21-rocan-dashboard-design.md`).

| Status | Method & path | Akses | Request | Respons |
|---|---|---|---|---|
| Baru | `GET /dashboard` | `rocan`, `satker` (miliknya) | Query opsional `fiscal_year` (2020–2100; di luar rentang → 422; kosong = semua tahun anggaran, `fiscal_year` di respons `null`) | 200 `DashboardResponse`. Peran lain → 403. |

`DashboardResponse`:

```json
{
  "fiscal_year": 2027,
  "requests": {"total": 3, "menunggu_verifikasi": 1, "lolos": 1, "tidak_lolos": 1, "dalam_proses": 1},
  "master_data": {
    "checklist": {"total": 41, "active": 41, "inactive": 0},
    "reference_documents": {"total": 10, "active": 10, "inactive": 0},
    "categories": {"total": 4, "active": 4, "inactive": 0},
    "master_ro": {"total": 670, "active": 670, "inactive": 0}
  },
  "units": [{"unit_eselon1_code": "…", "unit_eselon1_name": "…", "unit_eselon2_code": "…", "unit_eselon2_name": "…",
             "total": 3, "lolos": 1, "tidak_lolos": 1, "dalam_proses": 1}],
  "daily": [{"date": "2026-11-18", "count": 2}]
}
```

Aturan hitung:

- **Per usulan, bukan per versi.** Hanya versi terakhir setiap usulan yang dihitung (baris yang tidak menjadi `parent_request_id` baris lain). Daftar `GET /review-requests` juga hanya menampilkan versi terbaru.
- **Status final:** Lolos = `selesai_disetujui`, Tidak lolos = `selesai_revisi`; Dalam proses = `menunggu_review`, `dalam_proses`, `siap_diverifikasi`, `gagal`. Menunggu verifikasi = `siap_diverifikasi` (bagian dari Dalam proses). `total` = lolos + tidak_lolos + dalam_proses.
- **`units`:** dikelompokkan menurut pasangan unit di `hierarchy_snapshot` (unit saat diajukan). Nama dari daftar satuan kerja sekarang (§3.3.4); bila pasangan itu sudah tidak ada, nama di snapshot. Hanya unit yang punya pengajuan, urut total menurun lalu nama.
- **`daily`:** usulan baru (versi 1) per hari kalender WIB, hanya hari yang ada pengajuannya, urut naik. Jumlah semua hari = `requests.total`.
- **`master_data`:** Checklist = item checklist yang berlaku (nonaktif = `enabled: false`); Dokumen acuan = semua dokumen, aktif/nonaktif menurut `status` (yang masih diproses atau gagal hanya masuk total); Kategori = K1–K4 menurut `is_active`; Master RO = baris tahun `fiscal_year` menurut `is_active`. Hanya Master RO yang mengikuti `fiscal_year`.
- **Satker:** `requests` dan `daily` hanya pengajuan miliknya (per akun, sama dengan daftar pengajuan); `master_data` dan `units` bernilai `null`.

### 3.5 Pipeline review dan progres

**Review berjalan otomatis.** Pembuatan pengajuan (`POST /review-requests`, §3.4) dan resubmisi (`POST /review-requests/{id}/resubmit`) **langsung memicu** `review_task` di worker; status pengajuan berpindah `menunggu_review → dalam_proses` tanpa aksi manual. Tidak ada endpoint `start-review` untuk pengguna.

| Status | Method & path | Akses | Request | Respons |
|---|---|---|---|---|
| Baru | `POST /review-requests/{request_id}/retry-review` | `rocan` | Body kosong | 202 `{"review_request_id": "uuid", "run_id": "uuid", "status": "dalam_proses", "started_at": "RFC3339"}` |
| Baru | `GET /review-requests/{request_id}/progress` | Pemilik `satker`, `rocan` | — | 200 `ProgressResponse` |

Aturan pemicuan otomatis:

- Submit/resubmit yang berhasil membuat `REVIEW_RUN` baru dan men-enqueue `review_task`. Review memakai checklist versi aktif saat itu; tidak ada versi aktif → pengajuan tetap `menunggu_review` dan ROCAN diberi tahu (tidak ada run yang dibuat).
- Pengajuan yang sudah `dalam_proses` tidak memicu run kedua (idempoten per run; PRD FR-PIPE-02).

Aturan `retry-review` (hanya ROCAN, untuk kasus `gagal`):

- Hanya dari status `gagal`. Status lain → 409. Run sebelumnya tetap tersimpan sebagai riwayat.
- Dipakai ROCAN saat review otomatis gagal (mis. ekstraksi Tim 1 tidak menghasilkan keluaran valid) dan ROCAN memilih menjalankan ulang. Alternatifnya, ROCAN menilai sendiri lewat `POST /review-requests/{id}/verification-without-ai` (§3.6).
- Satker tidak memiliki endpoint pemicuan ulang.
- Review yang terhenti karena proses worker mati (memori habis, atau worker dimulai ulang saat deploy) dijadikan `gagal`, agar dapat dijalankan ulang. Tahap yang sedang berjalan menjadi `gagal` dengan `message` penyebabnya, tahap berikutnya `dilewati`. Pengajuan yang masih antre (semua tahap `menunggu`) tidak terpengaruh.

`ProgressResponse`:

```json
{
  "review_request_id": "uuid",
  "run_id": "uuid|null",
  "request_status": "dalam_proses",
  "extraction_path": "team1|docling_fallback|null",
  "stages": [
    {"stage": "extraction", "status": "selesai", "started_at": "RFC3339", "finished_at": "RFC3339", "message": null},
    {"stage": "format_check", "status": "berjalan", "started_at": "RFC3339", "finished_at": null, "message": null},
    {"stage": "sectioning", "status": "menunggu", "started_at": null, "finished_at": null, "message": null}
  ],
  "started_at": "RFC3339|null",
  "updated_at": "RFC3339"
}
```

- Frontend melakukan polling berkala (PRD K-18); interval default 5 detik saat halaman detail terbuka dan berhenti saat `request_status` bukan `dalam_proses` **[Usulan]**.
- Tidak ada persentase atau estimasi waktu selesai (PRD FR-PIPE-05).
- `message` hanya berisi pesan aman ditampilkan; detail teknis disimpan di log.
- Pengajuan yang belum pernah dipicu → `run_id: null`, semua tahap `menunggu`.

### 3.6 Hasil review, verifikasi, dan finalisasi

#### 3.6.1 `ResultItem`

```json
{
  "item_id": "uuid (ID stabil item checklist)",
  "display_code": "I.S.1",
  "section": "string",
  "inspection_type": "format_completeness|substance|tor_rab_alignment|reference_table|categorization",
  "method": "rule|lookup|llm_rag|llm|manual",
  "executor": "team1_lapis_a|app",
  "status": "Sesuai|Tidak Sesuai atau perlu revisi|Terjadi Kesalahan pada proses",
  "explanation": "string",
  "recommendation": "string?",
  "evidence": [
    {
      "source": "tor|rab|reference_document|reference_table",
      "document_id": "uuid|null",
      "page": 3,
      "block_id": "blk_003|null",
      "table_id": "tbl_001|null",
      "reference_table_row_id": "uuid|null",
      "quote": "kutipan verbatim|null",
      "section": "judul bagian TOR/RAB|null",
      "summary": "ringkasan satu kalimat dari model, bukan kutipan persis|null"
    }
  ],
  "calculation": {
    "formula": "string",
    "inputs": [{"label": "string", "value": 0, "source": "string"}],
    "result": 0
  },
  "error_reason": "string|null",
  "checked": "true|tidak ada (hanya di hasil_final, hanya untuk ROCAN)",
  "rocan_note": "string|null (hanya di hasil_final)"
}
```

- `calculation` hanya untuk item deterministik (BAS/SBM/rasio; PRD FR-TBL-07), selain itu `null`.
- `detail_table` (opsional, hanya IV.B-IV.D): tabel rincian pemeriksaan aturan Tim A, `{title, reference, tables: [{title, headers, rows, total_rows?}]}`, ditampilkan lewat tombol "Rincian". Ada juga pada butir `Terjadi Kesalahan pada proses`, karena barisnya menunjukkan bagian yang perlu diperiksa manual. Bentuknya sama dengan `format_check.items[].rincian` (`docs/api/team-a-extraction.md` bagian 5).
- `error_reason` wajib bila `status = Terjadi Kesalahan pada proses` (mis. "Hasil Lapis A tidak tersedia (jalur fallback)").
- Bukti dari LLM Tim B berisi `section` (judul bagian sumber) dan `summary`, bukan `quote`: Tim B meringkas, tidak mengutip. Validasinya: `evidence_id` dikenal, `bagian` sama dengan judul bukti, angka pada ringkasan ada di bukti, dan `PASS` wajib punya bukti TOR yang lolos. Bukti dari LLM Tim A berisi `quote` dari petik tunggal pada alasan.
- Setiap `quote` divalidasi ada pada sumber yang dirujuk; gagal validasi → item `Terjadi Kesalahan pada proses` (PRD FR-RAG-03).
- Di `hasil_final`, field AI (`explanation`, `recommendation`, `evidence`, `calculation`) adalah salinan `hasil_ai` dan tidak bisa diubah ROCAN. ROCAN hanya mengubah `status` (penilaiannya), `checked`, dan `rocan_note`.
- `checked: true` berarti item sudah dinilai ROCAN, termasuk bila penilaiannya sama dengan AI. Field ini tidak dikirim ke Satker.
- `rocan_note` adalah catatan ROCAN, terpisah dari tulisan AI. Satker melihatnya setelah finalisasi.

#### 3.6.2 `ReviewResultResponse`

```json
{
  "review_request_id": "uuid",
  "run_id": "uuid",
  "checklist_version_id": "uuid",
  "extraction_path": "team1|docling_fallback",
  "provenance": {
    "team1_job_id": "string|null",
    "extraction_schema_version": "1.0",
    "lapis_a_ruleset_version": "string|null",
    "reference_table_versions": ["uuid"],
    "llm_model": "string",
    "embedding_model": "string",
    "prompt_version": "string"
  },
  "hasil_ai": {
    "items": ["ResultItem"],
    "screening_2": {
      "claimed_category": "K1|K2|K3|K4",
      "recommended_category": "K1|K2|K3|K4|null",
      "ai_recommended_category": "K1|K2|K3|K4 (hanya bila dialihkan)",
      "redirect_reason": "string (hanya bila dialihkan)",
      "status": "Sesuai|Tidak Sesuai atau perlu revisi|Terjadi Kesalahan pada proses",
      "explanation": "string",
      "evidence": ["Evidence"]
    },
    "generated_at": "RFC3339"
  },
  "hasil_final": {
    "items": ["ResultItem"],
    "final_category": "K1|K2|K3|K4|null",
    "revision": 3,
    "updated_by": "uuid|null",
    "updated_at": "RFC3339|null"
  },
  "decision": "selesai_revisi|selesai_disetujui|null",
  "finalized_at": "RFC3339|null",
  "finalization_note": "string|null"
}
```

`finalization_note`: catatan ROCAN yang dikirim bersama `POST .../finalize` (`note`); terlihat oleh ROCAN dan Satker setelah finalisasi.

Status Screening 2: `Sesuai` bila rekomendasi sama dengan klaim; `Tidak Sesuai atau perlu revisi` bila berbeda; `Terjadi Kesalahan pada proses` bila gagal dinilai (PRD FR-S2-03 **[Usulan]**).

`hasil_final` dibuat sebagai salinan `hasil_ai` saat pipeline selesai, lalu diisi penilaian dan catatan ROCAN. `hasil_ai` tidak pernah berubah (PRD FR-VER-01).

#### 3.6.3 Endpoint

| Status | Method & path | Akses | Request | Respons |
|---|---|---|---|---|
| Ada | `GET /review-requests/{request_id}/result` | `rocan`; pemilik `satker` sejak `siap_diverifikasi` | — | `rocan`: 200 `ReviewResultResponse`. `satker`: 200 berisi `verified`, `hasil_final`, `decision`, `finalized_at`, `finalization_note` (tanpa `hasil_ai`, `provenance`, dan `checked`; `error_reason` diganti kalimat umum; `rocan_note` ikut setelah finalisasi; setiap butir membawa `criterion`, teks pertanyaan checklist dari versi checklist run itu, karena endpoint checklist khusus `rocan`). `ai_category` berisi rekomendasi kategori AI (`claimed_category`, `recommended_category`, `status`, `explanation`, `evidence`; tanpa jejak pemeriksaan per kategori, kegagalan ditulis kalimat umum tanpa bukti), sebelum dan sesudah finalisasi. `verified: false` (status `siap_diverifikasi`): `hasil_final` memuat hasil AI apa adanya, `final_category`, `decision`, dan `finalized_at` kosong. `verified: true` setelah finalisasi. Status lain → 404 (PRD K-32). Hasil belum ada → 404. |
| Ada | `PATCH /review-requests/{request_id}/result/final` | `rocan` | `{"expected_revision": 3, "items": [{"item_id": "uuid", "status": "Sesuai|Tidak Sesuai atau perlu revisi"?, "rocan_note": "string|null"?}], "final_category": "K1..KN"?, "category_note": "string"?}` | 200 `ReviewResultResponse` dengan `revision` bertambah. `category_note`: catatan ROCAN untuk kategori final (maks. 5000 karakter; kosong = hapus), dicatat di riwayat dan tampil di `hasil_final.category_note`, juga untuk Satker setelah finalisasi. Hanya saat status `siap_diverifikasi`; selain itu 409. `expected_revision` tidak sama dengan revisi tersimpan → 409 (optimistic concurrency). `rocan_note` wajib bila penilaian ROCAN berbeda dari `hasil_ai`. |
| Ada | `GET /review-requests/{request_id}/result/history` | `rocan` | — | 200 `[{"revision": 2, "item_id": "uuid|null", "field": "status", "old": "...", "new": "...", "change_reason": "...", "changed_by": "uuid", "changed_at": "RFC3339"}]` |
| Ada | `POST /review-requests/{request_id}/finalize` | `rocan` | `{"decision": "selesai_revisi|selesai_disetujui", "final_category": "K1..KN"?, "note": "string?"}` | 200 `ReviewResultResponse`. `final_category` opsional: bila kosong dipakai kategori final yang disimpan saat verifikasi (`PATCH /result/final`); bila keduanya kosong → 422. Status pengajuan berubah sesuai `decision`; `note` dicatat di riwayat (`field = "finalization"`). Hanya dari `siap_diverifikasi` → selain itu 409. Masih ada item `Terjadi Kesalahan pada proses` (gagal dinilai AI dan belum dinilai ROCAN) → 422 dengan daftar kodenya. Notifikasi di luar scope. |
| Baru | `POST /review-requests/{request_id}/verification-without-ai` | `rocan` | Body kosong | 201 `ReviewResultResponse`. Hanya dari `gagal` → selain itu 409. Lihat aturan verifikasi tanpa AI di bawah. |

Aturan tambahan `PATCH /result/final`:

- Per item hanya `status` dan `rocan_note` yang diterima; minimal salah satunya dikirim. Field AI (`explanation`, `recommendation`, `evidence`) atau field lain → 422. `item_id` yang tidak ada atau dikirim dua kali → 422.
- `status` hanya `Sesuai` atau `Tidak Sesuai atau perlu revisi` (`Terjadi Kesalahan pada proses` adalah hasil proses, bukan penilaian manusia) → selain itu 422; `null` eksplisit → 422. Mengirim `status` menandai item `checked: true`, walau nilainya sama dengan status tersimpan.
- `rocan_note`: spasi di awal/akhir dibuang, maks 5000 karakter; kosong atau `null` menghapus catatan.
- Item `checked` yang statusnya berbeda dari `hasil_ai` wajib punya `rocan_note` → bila tidak, 422. Item yang di `hasil_ai` berstatus `Terjadi Kesalahan pada proses` tidak wajib (AI tidak punya penilaian untuk dibantah).
- Setiap field yang benar-benar berubah (`status`, `checked`, `rocan_note`, `error_reason`) menjadi satu baris riwayat dengan nomor revisi baru. `change_reason` di riwayat berisi `rocan_note` item itu (kosong untuk baris `rocan_note` sendiri). Permintaan yang tidak mengubah nilai apa pun → 200 tanpa menaikkan revisi dan tanpa riwayat.
- Saat item berstatus `Terjadi Kesalahan pada proses` dinilai ROCAN, `error_reason` dikosongkan dan perubahan itu ikut tercatat.
- Perubahan `final_category` dicatat dengan `item_id = null`.
- Finalisasi tidak mewajibkan semua item `checked` (frontend meminta konfirmasi), tetapi mewajibkan tidak ada item `Terjadi Kesalahan pada proses`.

Aturan verifikasi tanpa AI (`POST /verification-without-ai`), untuk pengajuan yang review AI-nya `gagal` dan tidak dijalankan ulang:

- Hasil review dibuat dari **run terakhir** pengajuan itu: checklist versi run tersebut (item nonaktif tidak ikut) dan salinan kategori di `provenance`, bukan checklist yang aktif sekarang.
- Setiap item dan Screening 2 berstatus `Terjadi Kesalahan pada proses`. `error_reason` menyebut tahap yang gagal beserta pesannya, mis. "Review AI gagal pada tahap ekstraksi dokumen (Tahap ini belum tersedia); item dinilai ROCAN tanpa AI." `hasil_final` adalah salinannya dengan `revision = 0`.
- Pengajuan menjadi `siap_diverifikasi`, sehingga `retry-review` tidak berlaku lagi. Aturan `PATCH /result/final` dan finalisasi berlaku seperti biasa: setiap item wajib dinilai sebelum finalisasi, dan `rocan_note` tidak wajib karena AI tidak punya penilaian.
- Riwayat mencatat satu baris `field = "without_ai"` (`item_id = null`, `new = true`, `change_reason` = alasan di atas, `changed_by` = ROCAN).
- Pengajuan ditandai `verified_without_ai = true` (`ReviewRequestResponse`), ditampilkan sebagai label "Tanpa AI" di samping status. Tidak ada jalan kembali ke review AI untuk pengajuan itu.
- `hasil_final.updated_by`/`updated_at` diambil dari edit terakhir (bukan baris `finalization`).
- Penulisan (`PATCH`, `finalize`) mengunci baris pengajuan, sehingga edit dan finalisasi pada pengajuan yang sama diproses bergantian.

### 3.7 Checklist (ROCAN)

Checklist dikelola manual oleh ROCAN; tidak ada impor XLSX pada MVP (PRD K-23).

**Dua jenis item** (keputusan 20 Nov 2026):

| | Item bawaan Tim 1 (`builtin: true`) | Item buatan ROCAN (`builtin: false`) |
|---|---|---|
| Isi | Pemeriksaan milik Tim A: Lapis A (`format_completeness`, `rule`: Bagian I kecuali I.M-I.R, dan Bagian III), tabel acuan dan aturan (`reference_table`, `lookup`/`rule`: IV.B-D), serta butir TOR **I.M-I.R yang dinilai LLM Tim A** (`format_completeness`, `llm`, teks kriteria terkunci sesuai data latih model) | Bebas, di Screening 1 dan Screening 2 |
| Sumber | Tabel `checklist_builtin_items`, diisi skrip `backend/scripts/import_checklist_builtin_items.py`. Versi baru menyalin semua item bawaan yang tersedia, dalam keadaan aktif, di awal Screening 1 | Dikirim ROCAN |
| `method` | `rule` / `lookup` / `llm` (tetap; `llm` hanya I.M-I.R) | **Hanya `llm` atau `llm_rag`, dinilai LLM Tim B**: aturan dan tabel acuan tertanam di modul Tim A, jadi tidak bisa dibuat ROCAN |
| `executor` | Diturunkan: `team1_lapis_a` untuk format `rule` (Lapis A); `app` untuk tabel acuan (T4 memanggil lookup Tim A) dan butir `llm` | Selalu `app` (boleh tidak dikirim) |
| Yang bisa diubah ROCAN | **Hanya `enabled`** (aktif/nonaktif). Field lain yang dikirim diabaikan; item bawaan tidak bisa dihapus | Semua |

**Bagian TOR per item** (`evidence_requirements.tor_sections`): daftar kunci bagian TOR yang dikirim ke AI sebagai bukti. Item buatan ROCAN yang memeriksa TOR (`applies_to` `tor`/`tor_rab`) wajib mengisinya (`ChecklistItemWrite.tor_sections`, minimal satu; kunci tidak dikenal → 422). Pilihan dropdown dari `GET /checklist/items/tor-sections` (`rocan`) → `[{"key": "dasar_hukum", "label": "Dasar Hukum"}, ...]`; `seluruh_tor` berarti semua bagian. Judul bagian di TOR Satker dicocokkan lewat sinonim di backend (`app/services/review/sections.py`), mis. "G. Timeline" → `kurun_waktu`.

**Jenis dokumen acuan per item** (`evidence_requirements.reference_types`, hanya `method = llm_rag`): kunci jenis dokumen yang dicari sebagai rujukan (`rpjmn`, `rkp`, `renstra`, `sbm_bas`, `kepmen`, `pmk`, `perpres`, `direktif_presiden`, `pkpn`, `pn`, `lainnya`); kosong berarti semua jenis. Pilihan dari `GET /checklist/items/reference-types` (`rocan`). Kunci tidak dikenal atau dipakai pada item `llm` -> 422. Butir `II.A.1`, `II.B.1`, `II.B.2` mengikuti `CHECKLISTS_SCREENING1` (`services/retrieval/config.py`): section dicari lewat judulnya, jenis acuan tetap (`II.A.1`: `pkpn`, `pn`, `renstra`, `direktif_presiden`), dan `II.B.1`/`II.B.2` tanpa dokumen acuan; `tor_sections` dan `reference_types` item itu tidak dipakai. Untuk item lain, tahap retrieval (Screening 1) memakai bagian TOR terpilih sebagai query (chunk 900 token, overlap 100, tanpa batas jumlah), menggabungkan hasil per potongan dengan skor tertinggi, dan mengirim `RAG_TOP_K` potongan ke LLM Tim B sebagai bukti `REF1..` lengkap dengan judul dokumen, jalur bagian, dan halaman. Pencarian yang berhasil tetapi tidak menghasilkan potongan (mis. belum ada dokumen berjenis itu) bukan error: item dinilai dari bukti TOR saja dan hal itu tercatat di `run.provenance.retrieval`. `Terjadi Kesalahan pada proses` hanya bila pencarian itu sendiri gagal.

Item bawaan yang nonaktif tidak diperiksa dan tidak muncul di hasil review. Salinan di versi tidak ikut berubah bila daftar Tim 1 diimpor ulang; perubahan berlaku untuk versi yang dibuat setelahnya.

`ChecklistItemInput`:

```json
{
  "item_id": "uuid?",
  "display_code": "I.S.1",
  "section": "string",
  "inspection_type": "format_completeness|substance|tor_rab_alignment|reference_table|categorization",
  "method": "rule|lookup|llm_rag|llm|manual",
  "executor": "team1_lapis_a|app",
  "criterion": "string",
  "instructions": "string?",
  "pass_criteria": "string?",
  "source": "string?",
  "parent_item_id": "uuid?",
  "evidence_requirements": {},
  "enabled": "boolean? (hanya item bawaan)",
  "builtin": "boolean? (dari respons; diabaikan kecuali untuk membuang item bawaan yang sudah ditarik Tim 1)"
}
```

Item di respons selalu memuat `builtin` dan `enabled`. Frontend cukup mengirim balik item bawaan apa adanya dengan `enabled` yang diubah.

Aturan:

- **Penyimpanan sebagian.** `screening_1_items` dan `screening_2_items` masing-masing boleh `null` atau tidak dikirim:
  - di `POST`: Screening 1 hanya berisi item bawaan Tim 1, Screening 2 disimpan kosong (`[]`); keduanya diisi kemudian;
  - di `PUT .../items`: screening itu **tidak diubah**; minimal satu dari keduanya wajib dikirim (keduanya `null` → 422);
  - daftar yang dikirim **mengganti seluruh** isi screening itu;
  - daftar kosong `[]` → 422; gunakan `null` untuk "belum diisi". Screening yang sudah terisi tidak dapat dikosongkan lagi.
- **Aktivasi hanya untuk versi lengkap.** `activate: true` pada `POST` maupun `POST .../activate` → 422 selama Screening 1 tidak punya item aktif (item bawaan yang dinonaktifkan tidak dihitung), mis. `"Checklist belum bisa diaktifkan: Screening 1 masih kosong"`. Screening 2 tidak lagi disyaratkan: kriteria kategorisasi dikelola di halaman Kategori (§3.7.2) dan tidak dibaca review.
- Field body yang tidak dikenal → 422 (mis. salah ketik `screening_1`), agar isian tidak hilang diam-diam.
- Screening 2 berisi tepat satu item `categorization`; Screening 1 tidak boleh berisi item `categorization`. `screening_2_items` hanya disimpan untuk versi lama; review memakai kategori dari §3.7.2.
- Item buatan ROCAN: `section` dan `method` **wajib** (`section` kosong atau berisi spasi dianggap tidak diisi); `method` hanya `llm`/`llm_rag`; `executor = team1_lapis_a` dan `inspection_type = reference_table` ditolak, karena hanya ada sebagai item bawaan Tim 1 (PRD FR-TBL-01).
- Item ber-`builtin: true` yang `item_id`-nya tidak ada di daftar bawaan versi (mis. disalin dari versi lama padahal sudah ditarik Tim 1) dibuang.
- `item_id` unik dalam satu versi, **termasuk antar-screening**: pada `PUT` yang hanya mengirim satu screening, `item_id` screening tersimpan yang tidak dikirim ikut diperhitungkan. `item_id` dan `parent_item_id` berupa UUID. `item_id` yang tidak dikirim dibuat server.
- Pelanggaran kelengkapan dan aturan di atas dijawab **422 dengan `detail` berupa satu teks** yang menyebut setiap item bermasalah (memakai `display_code`, atau "Screening N item ke-M" bila kosong), misalnya `"Checklist belum valid: I.F.1 belum diisi: method; IV.T.2: cara memeriksa hanya llm (AI) atau llm_rag (AI dengan dokumen acuan); lookup hanya untuk item bawaan Tim 1"`. Nilai di luar daftar yang sah (mis. `method: "ai"`) tetap dijawab 422 bentuk validasi FastAPI.

| Status | Method & path | Akses | Request | Respons |
|---|---|---|---|---|
| Ada | `POST /checklists` | `rocan` | `{nama_versi, screening_1_items?: [ChecklistItemInput] \| null, screening_2_items?: [ChecklistItemInput] \| null, activate?: boolean}`; `activate` bawaan `false` | 201 `ChecklistVersionResponse`; screening yang `null` tersimpan `[]`. `activate: true` dengan screening kosong → 422. |
| Ada | `GET /checklists` | `rocan` | — | 200 daftar versi |
| Ada | `GET /checklists/active` | `rocan` | — | 200 versi aktif; 404 bila belum ada |
| Ada | `GET /checklists/{checklist_id}` | `rocan` | — | 200 `ChecklistVersionResponse`; 404 `"Versi checklist tidak ditemukan"` |
| Ada | `PUT /checklists/{checklist_id}/items` | `rocan` | `{screening_1_items?, screening_2_items?}`; yang `null`/tidak dikirim tidak diubah | 200 `ChecklistVersionResponse`. Versi yang sudah dipakai `review_run` → 409; buat versi baru. |
| Ada | `POST /checklists/{checklist_id}/activate` | `rocan` | — | 200; versi aktif lain dinonaktifkan. Screening 1 masih kosong → 422. |
| Ada | `DELETE /checklists/{checklist_id}` | `rocan` | — | 204. Hanya versi yang tidak aktif dan belum dipakai `review_run` (mis. draf yang batal); versi aktif → 409, sudah dipakai review → 409 (tetap disimpan sebagai jejak audit). |

`ChecklistVersionResponse`: `{id, nama_versi, screening_1_items, screening_2_items, is_active, is_complete, in_use, created_by, created_at}`.

- `is_complete`: Screening 1 punya item aktif, sehingga versi boleh diaktifkan.
- `in_use`: versi sudah dipakai `review_run`; isinya terkunci (`PUT` → 409) dan tidak bisa dihapus.
- Status untuk tampilan dapat diturunkan: aktif (`is_active`), terkunci (`in_use`), siap diaktifkan (`is_complete`), atau draf belum lengkap.

Contoh mengisi bertahap: `POST {"nama_versi": "v3"}` → `PUT .../items {"screening_1_items": [...]}` → `PUT .../items {"screening_2_items": [...]}` → `POST .../activate`.

### 3.7.1 Kelola checklist per item (halaman tabel)

Halaman Checklist mengelola **satu checklist yang berlaku**, item demi item. Versi tetap disimpan di belakang layar:

- **Checklist yang berlaku** = versi aktif, atau versi terbaru selama belum ada yang aktif.
- **Salin saat diubah:** perubahan pada versi yang sudah dipakai `review_run` disimpan sebagai versi baru (nama otomatis "Checklist DD-MM-YYYY HH:MM"); versi lama tetap utuh untuk hasil review lama.
- **Aktif otomatis:** checklist yang lengkap (punya item aktif) langsung menjadi versi aktif. Kategorisasi tidak lagi menjadi item checklist; lihat §3.7.2.
- Perubahan yang membuat **checklist aktif** tidak lengkap → 409 dan tidak ada yang berubah.
- Checklist pertama dibuat otomatis saat item pertama ditambahkan, berisi pemeriksaan bawaan yang tersedia.
- **Tidak ada hapus**: item yang tidak dipakai dinonaktifkan; item nonaktif tidak diperiksa dan tidak masuk hasil.
- Kode (`display_code`) item buatan ROCAN **wajib** dan **unik** di checklist (tanpa membedakan huruf besar/kecil), dan tidak boleh sama dengan pemeriksaan bawaan atau butir Tim A (`I.M.1`?`I.R.1`): kosong 422, bentrok 409. Kode dipakai sebagai pengenal di prompt AI, provenance, konteks kategorisasi, dan pesan ke pengguna; identitas item di data tetap `item_id`. Item lama yang belum berkode tetap terbaca dan baru diminta berkode saat diubah; item lama yang terlanjur berkode kembar tetap bisa diubah selama kodenya tidak diganti.
- Semua perubahan diproses bergantian (lock advisory yang sama dengan aktivasi).

`ChecklistItemWrite` (item buatan ROCAN; `PUT` mengganti semua isian):

```json
{
  "display_code": "II.B.1", "section": "string", "criterion": "string", "pass_criteria": "string",
  "applies_to": "tor|rab|tor_rab", "tor_sections": ["dasar_hukum", "biaya"],
  "method": "llm|llm_rag", "reference_types": ["rpjmn", "renstra"]
}
```

Arti tiap isian di form: `display_code` = Kode butir; `section` = Kelompok checklist; `criterion` = Pertanyaan pemeriksaan;
`pass_criteria` = Kriteria lolos; `applies_to` = Dokumen yang diperiksa; `tor_sections` = Bagian TOR yang diperiksa;
`method` = Cara memeriksa; `reference_types` = Data acuan.

Aturan isian (pelanggaran  422 kecuali disebut lain):

- `pass_criteria` **wajib**: itulah rubrik yang dibaca AI. Arahan tambahan untuk AI ditulis di sini juga.
- `tor_sections` (kunci dari `GET /checklist/items/tor-sections`, boleh lebih dari satu; juga dapat dibaca Satker untuk label) wajib bila `applies_to` memuat TOR.
- `reference_types` = **Data acuan**: kategori dokumen acuan (kunci dari `GET /checklist/items/reference-types`, boleh lebih dari satu) yang menjadi filter pencarian chunk di Qdrant; hanya untuk `method = llm_rag`; kosong = semua kategori.
  `GET /checklist/items/reference-types` mengembalikan `[{key, label, documents}]`; `documents` = jumlah dokumen acuan aktif berjenis itu (0 = pencarian tidak menemukan apa pun).
- `llm_rag` tidak boleh untuk `applies_to = rab`: dokumen acuan dicari dari isi TOR.
- `inspection_type`, `instructions`, dan `source` **tidak lagi diisi** (422 bila dikirim). Backend menurunkan `inspection_type` (`tor_rab` menjadi `tor_rab_alignment`, selain itu `substance`) dan mengosongkan `instructions` dan `source` saat item disimpan; ketiganya tetap ada pada pemeriksaan bawaan dan item lama yang belum diubah.

Field tidak dikenal → 422. `executor` selalu `app`.

`ChecklistItemsView`: `{checklist_id, is_active, missing: [string], items: [item + screening: 1]}`. Item Screening 1 sesuai urutan; item kategorisasi versi lama tidak ditampilkan tetapi tetap tersimpan di versinya. Setiap item memuat `applies_to`, `builtin`, `enabled`.

| Status | Method & path | Akses | Request | Respons |
|---|---|---|---|---|
| Ada | `GET /checklist/items` | `rocan`, `satker` (hanya baca) | - | 200 `ChecklistItemsView`; belum ada checklist: `checklist_id: null`, `items: []`. **Satker** hanya menerima item aktif tanpa `executor` dan `parent_item_id`, dengan `checklist_id: null` dan `missing: []`. Semua endpoint tulis checklist tetap `rocan` (Satker 403). |
| Ada | `GET /checklist/items/{item_id}` | `rocan` | — | 200 satu item; 404 `"Item checklist tidak ditemukan"` |
| Ada | `POST /checklist/items` | `rocan` | `ChecklistItemWrite` | 201 `ChecklistItemsView`. `inspection_type: categorization` → 422. Kode sudah dipakai → 409 |
| Ada | `PUT /checklist/items/{item_id}` | `rocan` | `ChecklistItemWrite` | 200; pemeriksaan bawaan → 409; kode sudah dipakai item lain → 409 |
| Ada | `PATCH /checklist/items/{item_id}/status` | `rocan` | `{"enabled": boolean}` | 200; berlaku untuk semua item, termasuk pemeriksaan bawaan |
| Ada | `DELETE /checklist/items/{item_id}` | `rocan` | - | 200 checklist yang berlaku setelah item dihapus. Hanya item buatan ROCAN: pemeriksaan bawaan → 409 (nonaktifkan saja), item yang masih punya sub-item → 409, checklist aktif yang menjadi tidak lengkap → 409. Versi yang sudah dipakai review disalin dulu, jadi hasil lama tidak berubah. |

**Urutan item** selalu mengikuti kode (I.A.1, I.B.1, …, I.M.2, I.M.10, II.A.1, …, IV.D.1): bagian pertama dibaca sebagai angka Romawi, angka sebagai bilangan, huruf menurut abjad; item tanpa kode paling akhir. Urutan ini dipakai saat menyimpan (`screening_1_items`), di halaman Checklist, dan di hasil review. Endpoint atur urutan (`PUT /checklist/items/order`) sudah dihapus.

**Kode item unik** (`display_code`) di satu checklist: dibandingkan dengan semua item, termasuk pemeriksaan bawaan dan item nonaktif; spasi di tepi dan huruf besar/kecil diabaikan. Menambah atau mengubah item ke kode yang sudah dipakai → 409, mis. `"Kode II.B.1 sudah dipakai item lain (nonaktif); gunakan kode lain"`. `POST`/`PUT /checklists` dengan kode kembar → 422. Kode butir Tim A (mis. `I.M.1`) juga ditolak untuk item buatan ROCAN walau pemeriksaan bawaannya belum ada di checklist. Item lama yang terlanjur berkode kembar tetap bisa diubah selama kodenya tidak diganti. Pemeriksaan bawaan baru tidak ditambahkan ke checklist bila kodenya sudah dipakai item buatan ROCAN.

Pemeriksaan bawaan mendapat `applies_to` dari kolom yang diisi skrip impor (migration `0006`).

### 3.7.2 Kategori RO (halaman Kategori)

ROCAN menambah kategori dan mengelola nama, deskripsi, kriteria, dan statusnya. RO Non-Strategis selalu aktif dan muncul pada urutan terakhir. Migration `0011_dynamic_categories` menyimpan referensi kategori sebagai relasi ke katalog.

`code` adalah pengenal tetap yang dikirim pada URL, pengajuan, filter, dan finalisasi. `display_code` adalah nomor yang ditampilkan kepada pengguna. Setelah satu kategori ditambahkan, kategori baru tampil sebagai K4 dan RO Non-Strategis tampil sebagai K5. Pengenal RO Non-Strategis dalam pengajuan lama tetap K4.

| Method & path | Akses | Request | Respons |
|---|---|---|---|
| `GET /categories` | semua peran | — | `CategoryResponse[]`, urut menurut nomor tampil, cadangan terakhir |
| `GET /categories/{code}` | semua peran | — | 200; format kode salah → 422; kode belum terdaftar → 404 |
| `POST /categories` | ROCAN | `{name, description?, criteria?: [{question, detail?, reference?}], question?, tor_sections?: string[], reference_types?: string[]}` | 201; kategori aktif ditambahkan sebelum cadangan. `criteria[].question` = ciri kategori (dipecah pada " / "), `detail` = keterangannya; `question` = pertanyaan ya/tidak untuk AI (kosong = nama kategori); `tor_sections` = bagian TOR yang dibaca (kunci `section_options`, kosong = seluruh TOR); `reference_types` = jenis dokumen acuan pembanding (kosong = tanpa acuan). Kunci yang tidak dikenal → 422. |
| `PUT /categories/order` | ROCAN | `{codes: string[]}`: semua kategori selain cadangan, dari nomor terkecil | 200 `CategoryResponse[]` urutan baru; daftar yang tidak memuat tepat semua kategori non-cadangan → 422. Nomor tampilan = posisi; pengajuan yang sudah dikirim tetap memakai `category_snapshot`. |
| `PUT /categories/{code}` | ROCAN | Bentuk yang sama dengan POST | 200; perubahan nama cadangan → 409 |
| `PATCH /categories/{code}/status` | ROCAN | `{is_active: boolean}` | 200; penonaktifan cadangan → 409 |
| `DELETE /categories/{code}` | ROCAN | - | 204; kategori cadangan → 409; kategori yang sudah dipakai pengajuan (klaim Satker atau kategori final) → 409 (nonaktifkan saja); kode belum terdaftar → 404. Kode tidak dipakai ulang; nomor tampilan menyesuaikan. |

Respons memuat `code`, `display_code`, `is_fallback`, `name`, `description`, `criteria`, `is_active`, dan `updated_at`. Pengajuan baru membutuhkan kategori aktif. Revisi boleh mempertahankan kategori lama.

Saat review dimulai, sistem menyimpan salinan katalog di `review_runs.provenance.categories`. Screening 2 memakai kategori aktif dari salinan tersebut. Untuk K1-K3, potongan dokumen acuan (maks. 2 per kategori, jenis dokumen tetap di `services/retrieval/config.py`) ikut dikirim ke model sebagai konteks; bukti tetap wajib dari TOR, dan pencarian yang gagal tidak menggagalkan kategorisasi. Urutan penilaian mengikuti katalog. RO Non-Strategis dipilih setelah seluruh kategori aktif sebelumnya dinyatakan tidak memenuhi kriteria. Hasil yang tidak pasti dilaporkan sebagai kesalahan proses.

### 3.8 Dokumen acuan (korpus RAG)

`ReferenceDocument`:

```json
{
  "id": "uuid",
  "title": "string",
  "doc_type": "rpjmn|rkp|renstra|sbm_bas|kepmen|pmk|perpres|direktif_presiden|pkpn|pn|lainnya",
  "number": "string|null",
  "effective_year": 2026,
  "validity": "berlaku|draf|historis",
  "filename": "string",
  "sha256": "hex",
  "status": "pending|processing|active|failed|inactive",
  "chunks_count": 0,
  "error_message": "string|null",
  "needs_reingest": false,
  "uploaded_by": "uuid",
  "uploaded_at": "RFC3339",
  "processed_at": "RFC3339|null"
}
```

| Status | Method & path | Akses | Request | Respons |
|---|---|---|---|---|
| Ada | `POST /reference-documents` | `rocan` | multipart: `file` (`.pdf`, `.docx`, `.xlsx`, maks `REFERENCE_DOCUMENT_MAX_FILE_SIZE_MB` = 100 MB), `title`, `doc_type`, `validity`, `number?`, `effective_year?` | 202 `ReferenceDocument` (`pending`); ingestion asinkron dimulai. Checksum sama → 409 `{"detail": "...", "id": "<uuid dokumen yang ada>"}` (PRD FR-DOC-06). Antrean tidak tersedia → 503, dokumen `failed` (bisa di-reingest). |
| Ada | `GET /reference-documents?status=&doc_type=&validity=` | `rocan` | — | 200 `ReferenceDocument[]` |
| Baru | `GET /reference-documents/active?doc_type=&validity=` | `rocan`, `satker` | - | 200 `[{id, title, doc_type, number, effective_year, validity, uploaded_at}]`: hanya dokumen **aktif**, tanpa nama berkas, hash, status pemrosesan, galat, atau pengunggah; paginasi biasa. Daftar lengkap dan semua endpoint tulis dokumen acuan tetap `rocan` (Satker 403). |
| Ada | `GET /reference-documents/{doc_id}` | `rocan` | — | 200 `ReferenceDocument` |
| Baru | `GET /reference-documents/{doc_id}/file` | `rocan`, `satker` | — | 200 berkas asli: PDF `inline` (`application/pdf`), DOCX/XLSX `attachment`. Dokumen atau berkas tidak ada → 404; `satker` hanya dokumen `active` (selain itu 404). |
| Baru | `PUT /reference-documents/{doc_id}` | `rocan` | JSON `{title, doc_type, validity, number?, effective_year?}` (`number`/`effective_year` null = dikosongkan) | 200 `ReferenceDocument`. Saat `pending`/`processing` → 409. Dokumen `active`/`inactive`: label chunk di Qdrant (`title`, `category`, `effective_year`, `number`) diperbarui dulu; Qdrant gagal → 503 dan metadata tidak berubah. Vektor tidak di-embed ulang, sehingga judul dan tahun lama tetap di teks vektor sampai `reingest`; bila judul atau tahun berubah, `needs_reingest` menjadi `true` (tetap `true` walau diubah kembali). Keberlakuan hanya di database. Jenis yang pindah ke/dari `sbm_bas` mengubah isi chunk (baris tabel SBM/BAS tidak di-embed): dokumen `active` langsung di-ingest ulang (respons `pending`), dokumen `inactive` → 409 (aktifkan dulu). Dokumen `failed`: hanya database. |
| Ada | `POST /reference-documents/{doc_id}/reingest` | `rocan` | — | 202 (`pending`); chunk baru di-upsert dulu, chunk lama yang tidak terpakai dihapus setelahnya. Hanya dari `active`/`failed`/`pending` (`pending`: tugasnya bisa hilang saat worker dimatikan paksa); `processing`/`inactive` → 409. `needs_reingest` kembali `false`. Saat worker menyala, tugas dokumen `pending` dikirim ulang; tugas kembar untuk dokumen yang tidak lagi `pending` dilewati. |
| Ada | `POST /reference-documents/{doc_id}/deactivate` | `rocan` | — | 200; hanya dari `active`. Status `inactive`, chunk ditandai `doc_acuan_status=inactive` di Qdrant sehingga tidak diambil retrieval. Qdrant gagal → 503, status tidak berubah. |
| Ada | `POST /reference-documents/{doc_id}/activate` | `rocan` | — | 200; hanya dari `inactive` (yang hanya dapat dicapai dari `active`). Qdrant gagal → 503. |
| Ada | `DELETE /reference-documents/{doc_id}` | `rocan` | — | 204; semua status kecuali `pending` dan `processing` (sedang diproses → 409). Chunk di Qdrant (termasuk sisa ingestion sebelumnya), baris, dan berkas dihapus, jadi berkas yang sama bisa diunggah lagi. Qdrant gagal → 503, dokumen tidak dihapus. |

`doc_type` mengikuti `services/ingestion_data_acuan/categories.py` dan disimpan sebagai `category` pada payload chunk Qdrant (filter retrieval).

Retrieval adalah antarmuka internal worker (bukan endpoint publik) dengan masukan: teks query, `top_k`, filter `status=active`, `doc_type`, `effective_year`, `validity`; keluaran: chunk dengan `chunk_id`, `document_id`, `page`, `section`, `text`, `score`.

### 3.9 Tabel acuan BAS/SBM (tidak ada endpoint, PRD K-28)

Tabel BAS/SBM berupa JSON statis yang diekstrak dan diverifikasi Tim 1 (Tim A), disimpan di VPS di luar repo, dan dibaca fungsi lookup modul Tim 1 pada tahap T4. Tidak ada endpoint `/reference-tables` untuk ekstraksi, impor, atau aktivasi. Referensi KRO/RO memakai Master RO.

### 3.10 Kurasi data SFT (dikeluarkan dari MVP)

Tidak ada endpoint `/curation/*`. SFT dilakukan terpisah oleh Tim A dan Tim B (PRD K-31).

### 3.11 Notifikasi

**Dihapus dari scope** (keputusan klien, 5 Nov 2026). Tidak ada notifikasi in-app maupun email: endpoint `/notifications`, tabel `notifications` (migration `0002_drop_notifications`), task Celery, dan konfigurasi SMTP sudah dihapus.

Pengguna melihat perubahan lewat data yang sudah ada: Satker lewat status pengajuannya (`GET /review-requests`), ROCAN lewat daftar pengajuan dengan filter `status` (mis. `siap_diverifikasi`, `gagal`).

### 3.12 Health dan dokumentasi

| Status | Method & path | Akses | Respons |
|---|---|---|---|
| Ada | `GET /health` | Publik | 200 `{"status": "ok", "app": "string", "version": "string"}` — liveness. |
| Ada | `GET /health/ready` | Publik (jaringan internal) | 200/503 `{"status": "ok|degraded|down", "checks": {"postgres": "ok", "redis": "ok", "qdrant": "ok", "team1": "ok|down|unknown", "docling": "ok|down|unknown"}}`. Hanya PostgreSQL dan Redis yang menyebabkan 503 (`down`); Qdrant atau Docling gagal → 200 `degraded`. `unknown` tidak menurunkan status: Docling bila `DOCLING_BASE_URL` kosong, Tim 1 selalu (modul in-repo, tidak bisa di-ping). Cek berjalan paralel: batas 2 detik untuk layanan internal (PostgreSQL, Redis, Qdrant) dan 5 detik untuk Docling kampus (lewat internet); respons paling lama ±6 detik. Detail error hanya di log. |
| Ada | `GET /docs`, `GET /redoc`, `GET /openapi.json` | Publik | Dokumentasi runtime bawaan FastAPI: Swagger UI, ReDoc, dan schema OpenAPI yang dihasilkan otomatis dari router. Dapat dimatikan dengan `ENABLE_API_DOCS=false` (dimatikan di produksi; ketiga URL lalu 404). |

## 4. Modul Ingestion TOR/RAB Tim 1 (in-repo)

> **Bentuk data keluaran `extract()` kini diatur di [`team-a-extraction.md`](team-a-extraction.md) (versi 2.0).** Bagian 4.1-4.4 di bawah yang menyebut `team1-extraction.schema.json` (v1.0, `blok[]`, `halaman[]`) dan `format_check` v0.1 sudah digantikan oleh dokumen itu; sisanya (modul in-repo, dipanggil worker, tanpa `index()`) tetap berlaku.

Ekstraksi TOR/RAB + Lapis A dikerjakan Tim 1 sebagai **modul Python di dalam repositori backend**, bukan service HTTP terpisah. Kode Tim 1 berada di `backend/app/services/ingestion_tor_rab/`; backend meng-`import` dan memanggil fungsinya langsung dalam proses worker (`review_task`).

> Perubahan dari model sebelumnya (service HTTP `/v1/jobs` + callback HMAC) didokumentasikan di `docs/archive/api-team1-http-contract.md`. Model HTTP tidak lagi berlaku.

### 4.1 Interface yang disediakan Tim 1

Modul `app.services.ingestion_tor_rab` wajib mengekspor `extract`. Backend tidak memanggil `index` (PRD K-27); stub-nya masih ada di modul sampai dihapus Tim 1 (PRD OQ-17).

```python
def extract(tor_path: str, rab_path: str) -> dict:
    """Ekstraksi TOR dan RAB menjadi satu dict.

    Keluaran memuat dua dokumen hasil ekstraksi dan hasil Lapis A:
        {
          "schema_version": "1.0",
          "tor":          <obj valid thd team1-extraction.schema.json>,
          "rab":          <obj valid thd team1-extraction.schema.json>,
          "format_check": <obj valid thd team1-format-check.schema.json | null>,
          "lapis_a_ruleset_version": "string | null",
          "warnings": ["string", ...]
        }

    Pemilihan jalur (model internal Tim 1 vs fallback Docling) adalah
    tanggung jawab modul ini; backend tidak memilih jalur ekstraksi.
    Kegagalan dinyatakan dengan melempar exception (lihat 4.3).
    """

```

- `extract()` tidak melakukan I/O jaringan ke layanan Tim 2; semua dependensi ekstraksi Tim 1 masuk ke `requirements.txt` backend.
- Kontrak data keluaran `extract().tor`/`.rab` tetap `schemas/team1-extraction.schema.json` (draft v1.0); `format_check` tetap `schemas/team1-format-check.schema.json` **[OQ-04]**.

### 4.2 Pemakaian oleh worker

Dalam `review_task` (tahap T1 extraction):

1. `extracted = extract(tor_path, rab_path)`.
2. Validasi `extracted["tor"]` dan `["rab"]` terhadap `team1-extraction.schema.json`; `schema_version` mayor harus `1`.
3. Simpan sebagai `ExtractionResult` (kind `tor`/`rab`/`format_check`).
4. Lanjut ke tahap berikut (format_check sampai aggregation).

`review_request_id` dan path file berasal dari storage aplikasi. Identitas pengguna tidak diteruskan ke modul Tim 1.

### 4.3 Validasi keluaran dan kegagalan

- Keluaran TOR/RAB yang tidak valid terhadap schema, atau `schema_version` mayor bukan 1, membuat tahap `extraction` untuk dokumen tersebut `gagal`; item terkait `Terjadi Kesalahan pada proses`.
- `dokumen.jenis = TIDAK_DIKENALI` membuat dokumen tersebut tidak diproses lebih lanjut (bukan error sistem).
- Bila `extract()` melempar exception atau kedua dokumen gagal: status pengajuan `gagal`, run tetap tersimpan, dan ROCAN melihatnya lewat daftar pengajuan berstatus `gagal` untuk menangani manual (menjalankan ulang via `retry-review` section 3.5, atau menilai sendiri via `verification-without-ai` section 3.6). Satker tidak dilibatkan saat `gagal`.
- `kualitas_ekstraksi.skor < 0.7` ditandai untuk perhatian ROCAN (ambang dari deskripsi schema, bukan nilai yang divalidasi).

### 4.4 Pemetaan hasil Lapis A ke checklist

- `format_check.items[].item_code` dicocokkan dengan `display_code` item bawaan Tim 1 ber-`executor = team1_lapis_a` yang **aktif** di versi checklist yang dipakai (§3.7). Daftar item bawaan diimpor dari daftar Tim 1 dengan `backend/scripts/import_checklist_builtin_items.py`.
- Item `team1_lapis_a` yang tidak ada di hasil Lapis A menjadi `Terjadi Kesalahan pada proses`, `error_reason` "Item tidak ada pada hasil Lapis A".
- `item_code` Tim 1 yang tidak ada di checklist aktif diabaikan untuk Hasil_AI dan dicatat di log.
- `bukti[]` dipetakan ke `evidence[]` (`source` = `tor`/`rab`, `page`, `block_id`, `table_id`, `quote`).
- Pemetaan 38 item Lapis A ke kode checklist klien disepakati bersama Tim 1 **[OQ-04]**.

---


## 5. Doclingo (Docling kampus)

Disediakan BTD UGM; aplikasi tidak men-deploy Docling (PRD K-03, K-29). Sumber: Dokumentasi Doclingo v0.2.0 (kode per 7 November 2026).

### 5.1 Konvensi

| Topik | Aturan |
|---|---|
| Base URL | `https://dts-lab.web.id/doclingo` (konfigurasi `DOCLING_BASE_URL`). Rute di bawah base path `/doclingo/`. |
| Autentikasi | `Authorization: Bearer <kunci agen>` (konfigurasi `DOCLING_API_KEY`). Login Google aktif, jadi permintaan tanpa kunci dijawab `401 login_required`. Kunci diminta ke admin Doclingo dan hanya disimpan di `.env`. |
| Alur job | `POST /api/convert?format=json&extract_images=false` (badan = isi berkas mentah, header `X-Filename` ter-encode persen) → `202 {"jobId"}`; `GET /api/jobs/{id}` sampai `status` `done`/`error`; `GET /api/jobs/{id}/download` → JSON `DoclingDocument`. |
| Batas | 50 MB, 500 halaman, antrean 8 job (penuh → `503 busy`), satu job diproses pada satu waktu. Restart layanan menggagalkan job yang sedang berjalan. Unggahan yang ditolak karena penuh (503/429) bukan galat dokumen: bagian itu menunggu giliran dan diunggah lagi (jeda `DOCLING_BUSY_RETRY_SECONDS`, atau begitu ada bagian lain selesai); menyerah hanya bila selama `DOCLING_BUSY_TIMEOUT_SECONDS` tidak satu bagian pun diterima. |
| Dokumen panjang | Tidak ada opsi rentang halaman. Worker memotong PDF per `DOCLING_PAGES_PER_PART` halaman, bawaan 50 (`pypdfium2`), mengirim tiap bagian sebagai job sendiri, lalu menggabungkan hasilnya dengan `DoclingDocument.concatenate` (nomor halaman asli kembali karena bagian berurutan mulai halaman 1). |
| Polling | Jeda `DOCLING_POLL_INTERVAL_SECONDS` (3 detik); batas 30 menit per bagian. |
| Galat | `{"error": {"code", "message"}}`; pesan diteruskan ke `error_message` dokumen. |
| Health | `GET /healthz` (tanpa autentikasi) dipakai `/api/v1/health/ready`. |
| Masa simpan | Hasil job kunci agen disimpan 7 hari; worker langsung mengunduhnya. |

### 5.2 Pemakaian per kebutuhan

| Kebutuhan | Endpoint Doclingo | Keluaran yang dipakai |
|---|---|---|
| Ingestion dokumen acuan (§3.8) | `POST /api/convert?format=json` per bagian ≤100 halaman | JSON `DoclingDocument`; chunking di aplikasi (`ingestion_data_acuan/docling.py`). Jumlah chunk 0 → ingestion `failed` (PRD FR-DOC-04). |
| Fallback ekstraksi TOR/RAB (§5.3) | Ditentukan modul Tim 1 (mis. `format=md,json`) | Dipetakan ke `team1-extraction.schema.json`. **Dipakai di dalam modul `ingestion_tor_rab` Tim 1**, bukan oleh orchestrator backend. |

### 5.3 Pemetaan fallback ke kontrak ekstraksi **[Usulan]**

Fallback ini **internal modul `ingestion_tor_rab` Tim 1** (§4): bila jalur ekstraksi utama Tim 1 gagal, modul boleh memakai Docling dan memetakan keluarannya ke JSON yang **valid terhadap `team1-extraction.schema.json`** agar tahap hilir tidak berubah (PRD FR-EXT-07). Orchestrator backend hanya menerima hasil akhir `extract()`.

| Field kontrak | Sumber dari Docling |
|---|---|
| `schema_version` | `"1.0"` |
| `dokumen.id`, `nama_file`, `hash`, `diproses_pada` | Dibuat aplikasi |
| `dokumen.jenis` | Dari `kind` permintaan (`TOR`/`RAB`) |
| `dokumen.jumlah_halaman`, `halaman[]` | Teks per halaman dari keluaran JSON Docling |
| `blok[]` | Heading, paragraf, daftar, tabel dari struktur dokumen Docling |
| `tabel[]` | Tabel Docling; `jumlah_kolom_konsisten` dihitung aplikasi |
| `dokumen.kualitas_ekstraksi` | `skor` tidak tersedia secara setara → diisi `0` dan dijelaskan di `catatan` |
| `tanda_tangan[]` | Tidak dihasilkan; dicatat di `peringatan[]` (`kode = LAINNYA`) |
| `peringatan[]` | Selalu memuat penanda "jalur fallback Docling" |

### 5.4 Tidak ada collection `tor_rab` (PRD K-27)

TOR/RAB tidak di-embed sebagai passage dan tidak disimpan di Qdrant. Hasil ekstraksi sudah terbagi per bagian (`blok[]`); tahap T3 memilih bagian per item checklist dan memotong bagian yang terlalu panjang tanpa embedding. Tahap T5 memakai potongan bagian TOR sebagai query ke `doc_acuan`. Setting `QDRANT_TORRAB_COLLECTION_NAME` dan fungsi `retrieve_tor_rab()` sudah dihapus.

---

## 6. Tahapan Pipeline dan Pemetaan Hasil

| `pipeline_stage` | PRD | Pelaksana | Masukan → keluaran |
|---|---|---|---|
| `extraction` | T1 | Modul `ingestion_tor_rab` Tim 1 (§4); fallback Docling internal modul (§5.3) | PDF → `ExtractionResult` TOR dan RAB |
| `format_check` | T2 | Tim 1 Lapis A (§4.4); jalur fallback → `dilewati` dan item Lapis A diberi `Terjadi Kesalahan pada proses` | Ekstraksi → item `format_completeness` |
| `sectioning` | T3 | Aplikasi | `blok[]` → bagian TOR/RAB per item checklist; bagian panjang dipotong tanpa embedding (PRD K-27) |
| `reference_table_check` | T4 | Modul Tim 1 (lookup BAS/SBM dari JSON statis, PRD K-28) + aplikasi (KRO, rasio) | Tabel RAB + JSON BAS/SBM + Master RO → item `reference_table` |
| `retrieval` | T5 | Aplikasi (Qdrant `doc_acuan`, PRD K-27) | Item substansi + potongan bagian TOR sebagai query → chunk acuan aktif |
| `substance_assessment` | T6 | Aplikasi (LLM) | Bagian dokumen + chunk + rubrik → item `substance` dan `tor_rab_alignment` |
| `categorization` | T7 | Aplikasi (LLM + RAG) | Klaim kategori + bukti → `screening_2` |
| `aggregation` | T8 | Aplikasi | Semua item → `hasil_ai`; status pengajuan `siap_diverifikasi` |

Kegagalan pada satu tahap setelah `extraction` tidak menggagalkan review; item terkait diberi `Terjadi Kesalahan pada proses` dan tahap ditandai `gagal` (PRD FR-PIPE-04).

---

## 7. Migrasi dari Runtime Saat Ini

| Runtime saat ini | Target kontrak | Perubahan |
|---|---|---|
| Prefix `/api/...` | `/api/v1/...` | Semua router; alias `/health` dipertahankan. |
| `/api/master-ro` CRUD RO tunggal | `/api/v1/master-data/*` | Hapus route lama setelah frontend pindah; tabel `master_ro` lama dimigrasi/diarsipkan. |
| `POST /api/review-requests` (`nama_program`, `master_ro_id`, `deskripsi_program`) | §3.4 (`title`, `description`, `fiscal_year`, `master_ro_row_id`, `proposal_category`) | Skema + migration database; snapshot hierarki. |
| Respons pengajuan memuat `tor_file_path`, `rab_file_path` | `documents.{tor,rab}` tanpa path | Endpoint unduh terpisah. |
| ~~`/api/doc-acuan`~~ | `/api/v1/reference-documents` | Selesai (10 Nov 2026). |
| Checklist tanpa `section`, `method`, `executor`; tanpa `reference_table` | §3.7 | Migration + validasi. |
| User tanpa unit | §3.2 | Kolom `unit_eselon1_*`, `unit_eselon2_*`. |
| Rencana SSE `/api/tasks/{id}/progress` | Polling `GET /review-requests/{id}/progress` | Tidak membuat endpoint SSE. |

Status runtime aktual dicatat di [`runtime-status.md`](runtime-status.md) dan wajib diperbarui setiap kali migrasi suatu grup endpoint selesai dan teruji.

## 8. Hal yang Masih Terbuka

| Topik | Rujukan |
|---|---|
| Interface modul `ingestion_tor_rab` Tim 1 (signature `extract`, dependensi) | PRD OQ-03; §4 |
| Format hasil Lapis A dan pemetaan 38 item | PRD OQ-04; `team1-format-check.schema.json` |
| Kriteria fallback (internal modul Tim 1) | PRD OQ-05; §4.3 |
| ~~Perlakuan item Lapis A pada jalur fallback~~ → **Diputuskan**: `Terjadi Kesalahan pada proses` (FR-EXT-08) | ~~PRD OQ-06~~ |
| ~~Penyimpanan token browser~~ → **Diputuskan**: localStorage (MVP) | ~~PRD OQ-07~~ |
| ~~Batas resubmisi dan ukuran file~~ → **Diputuskan**: 20 MB; batas 3 resubmisi dicabut (PRD K-35) | ~~PRD OQ-08~~ |
| ~~Pemanfaatan chunk TOR/RAB sebagai query retrieval~~ → **Diputuskan**: tidak ada retrieval TOR; potongan bagian TOR menjadi query ke `doc_acuan` (PRD K-27). Sisa: Tim 1 menghapus stub `index()` (PRD OQ-17) | §4.1, §5.4 |
| Kebijakan data layanan eksternal (Tim 1, Docling, LLM) | PRD OQ-01 |
