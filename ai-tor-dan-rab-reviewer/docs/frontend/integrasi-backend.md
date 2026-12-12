# Integrasi frontend dengan backend

Dokumen ini mencatat endpoint yang dipanggil frontend, mana yang sudah dilayani backend dan mana yang masih dijawab **data contoh** di `npm run dev`, serta apa yang harus dicek saat menyambungkan. Acuan bentuk data tetap [`docs/api/contract.md`](../api/contract.md); kondisi backend ada di [`docs/api/runtime-status.md`](../api/runtime-status.md).

Tabel status di bawah dijaga tes `frontend/src/api/mock/__tests__/record.test.ts`: tes gagal bila ada handler data contoh yang tidak tercatat di sini, atau sebaliknya.

Diperbarui: 14 November 2026, menyusul backend #25–#28 (filter dan paginasi daftar pengajuan, item checklist, Master RO manual, login dengan username).

## Cara kerja data contoh

- **Kapan aktif.** Hanya di `npm run dev`, dan bawaannya menyala. Matikan dengan variabel `VITE_MOCK_API=false`. Di PowerShell: `$env:VITE_MOCK_API='false'; npm run dev`. Di bash: `VITE_MOCK_API=false npm run dev`.
- **Penanda.** Selama aktif, setiap halaman menampilkan banner "Mode data contoh".
- **Tidak pernah ikut build produksi.** Image Docker juga bersih. Kode mock hanya dimuat lewat `import()` dinamis di `src/main.tsx`. `npm run build` diakhiri `scripts/check-no-mock.mjs`, yang menggagalkan build bila penanda `__MOCK_LAYER__` ditemukan di `dist/`.
- **Cara mencegat.** Adapter axios di `src/api/mock/` mencocokkan method dan path dengan tabel route (`src/api/mock/index.ts`). Yang cocok dijawab dari penyimpanan lokal; sisanya diteruskan ke backend asli lewat proxy dev (`vite.config.ts` meneruskan `/api` ke `http://localhost:8000`). Login dan semua endpoint berstatus `asli` selalu ke backend.
- **Bentuk balasan sama dengan backend.** Error berupa `{"detail": "..."}` dengan kode HTTP yang sama seperti kontrak. Balasan berupa salinan (seperti JSON lewat jaringan), dengan jeda 250 ms.
- **Penyimpanan.** Data contoh disimpan di `sessionStorage` dengan kunci `contoh-db`, per tab browser. Data bertahan saat halaman dimuat ulang, dan hilang saat tab ditutup. Untuk mengulang dari awal, tutup tab, atau hapus `contoh-db` di DevTools.
- **Id data contoh** selalu diawali `contoh-` (`src/api/sample.ts`).

### Status per jenis

- `asli`: dilayani backend, tanpa data contoh.
- `contoh`: endpoint belum ada di backend, dijawab data contoh. Hapus handler-nya saat backend siap.
- `overlay`: endpoint ada di backend, tetapi data contoh menjawab id berawalan `contoh-`. Saat ini tidak ada; overlay pengajuan contoh dihapus 14 November 2026 bersama data contoh Master RO, karena `/master-data/*` sudah asli.

## Status per endpoint

Path ditulis tanpa prefix `/api/v1`.

| Endpoint | Kontrak | Status | Dipakai di | Handler data contoh | Periksa saat menyambung |
|---|---|---|---|---|---|
| `POST /auth/login` | §3.1 | asli | Halaman masuk | – | Body `{username, password}`; username tidak membedakan huruf besar/kecil. |
| `POST /auth/refresh` | §3.1 | asli | `api/client.ts` | – | Refresh token dirotasi; frontend menyimpan pasangan baru. |
| `POST /auth/logout` | §3.1 | asli | Tombol Keluar | – | – |
| `GET /auth/me` | §3.1 | asli | Sesudah login | – | – |
| `POST /auth/change-password` | §3.1 | asli | Ubah kata sandi (semua peran) | – | Body `{current_password, new_password}`; balasan pasangan token baru yang langsung dipakai sesi ini. Sesi lain dicabut. |
| `GET /users` | §3.2 | asli | Akun | – | `limit` 50 dan `offset`; total dari `X-Total-Count`. |
| `POST /users` | §3.2 | asli | Akun | – | Form: username, kata sandi, peran, dan untuk Satker unit kerja lalu satuan kerja di bawahnya dari `GET /units` (hanya kode yang dikirim). Tanpa satuan kerja, form menyuruh ROCAN menambahkannya. Unit di luar daftar → 422, pesan ditampilkan apa adanya. |
| `PUT /users/{id}` | §3.2 | asli | Akun | – | Hanya field yang berubah yang dikirim; kata sandi hanya bila diisi. `null` untuk username/password/role/is_active ditolak 422. |
| `DELETE /users/{id}` | §3.2 | asli | Akun | – | – |
| `GET /master-data/fiscal-years` | §3.3.2 | asli | Form pengajuan, form akun, Master RO | – | `[{fiscal_year, active_row_count}]`, terbaru dulu. |
| `GET /units` | §3.3.4 | asli | Satuan kerja (ROCAN), form akun, form Master RO | – | – |
| `POST`/`PUT /units/eselon1`, `/units/eselon2` | §3.3.4 | asli | Satuan kerja (ROCAN) | – | – |
| `GET /master-data/programs` | §3.3.2 | asli | Form pengajuan | – | Satker disaring per pasangan unit Eselon I + II. |
| `GET /master-data/activities` | §3.3.2 | asli | Form pengajuan | – | – |
| `GET /master-data/kros` | §3.3.2 | asli | Form pengajuan | – | – |
| `GET /master-data/ros` | §3.3.2 | asli | Form pengajuan | – | `id` baris dipakai sebagai `master_ro_row_id`. |
| `GET /master-data/rows` | §3.3.3 | asli | Master RO | – | Termasuk baris tersembunyi; `limit`/`offset`, header `X-Total-Count`. |
| `POST /master-data/rows` | §3.3.3 | asli | Master RO | – | Baris baru tersembunyi; kombinasi kembar 409. |
| `PUT /master-data/rows/{id}` | §3.3.3 | asli | Master RO | – | Baris `in_use` tidak bisa diubah (409); tombol Ubah dinonaktifkan. |
| `DELETE /master-data/rows/{id}` | §3.3.3 | asli | Master RO | – | Baris `in_use` tidak bisa dihapus (409). |
| `POST /master-data/rows/{id}/activate` | §3.3.3 | asli | Master RO | – | – |
| `POST /master-data/rows/{id}/deactivate` | §3.3.3 | asli | Master RO | – | – |
| `POST /master-data/fiscal-years/{fiscal_year}/activate` | §3.3.3 | asli | Master RO (Terbitkan tahun) | – | – |
| `POST /review-requests` | §3.4.2 | asli | Form pengajuan | – | – |
| `GET /dashboard` | §3.4.3 | asli | Dashboard (ROCAN dan Satker; halaman pertama keduanya) | – | Satu request per tahun anggaran (`?tahun=` di URL, bawaan tahun terbaru dari `GET /master-data/fiscal-years`). Tab grafik mengelompokkan `daily` di browser (30 hari, 12 minggu, 12 bulan, per tahun; berakhir hari ini WIB), tanpa request baru. Satker: `master_data` dan `units` `null`, bagiannya tidak tampil. |
| `GET /review-requests` | §3.4.2 | asli | Daftar pengajuan | – | Semua filter dan paginasi di server; jumlah per status dibaca dari `X-Total-Count`. |
| `GET /review-requests/{id}` | §3.4.2 | asli | Rincian pengajuan | – | – |
| `GET /review-requests/{id}/versions` | §3.4.2 | asli | Rincian pengajuan | – | Urut `version_number`; jumlah revisi dibaca dari versi pertama. |
| `GET /review-requests/{id}/documents/{kind}` | §3.4.2 | asli | Rincian, verifikasi | – | – |
| `POST /review-requests/{id}/resubmit` | §3.4.2 | asli | Rincian pengajuan | – | – |
| `GET /review-request-drafts` | – | asli | Daftar pengajuan (bagian Draf), form revisi | – | `?parent_request_id=` mencari draf revisi satu versi. |
| `POST /review-request-drafts` | – | asli | Form pengajuan, form revisi (Simpan draf pertama) | – | – |
| `GET /review-request-drafts/{id}` | – | asli | Form pengajuan dari draf (`/pengajuan/draf/:id`) | – | – |
| `PUT /review-request-drafts/{id}` | – | asli | Form pengajuan, form revisi (Simpan draf berikutnya) | – | Isian teks yang tidak dikirim dikosongkan; PDF yang tidak dikirim tetap tersimpan. |
| `DELETE /review-request-drafts/{id}` | – | asli | Daftar pengajuan, form pengajuan, form revisi | – | – |
| `GET /review-request-drafts/{id}/documents/{kind}` | – | asli | Form pengajuan, form revisi (buka PDF draf) | – | – |
| `POST /review-request-drafts/{id}/submit` | – | asli | Form pengajuan, form revisi (Kirim) | – | Aturan sama dengan `POST /review-requests` / `resubmit`. |
| `POST /review-requests/{id}/retry-review` | §3.5 | contoh | Rincian (ROCAN, status gagal) | `routes/reviewRequests.ts` | Data contoh menjawab 503 "Pipeline review belum tersedia di backend". Hapus handler saat backend siap. |
| `GET /review-requests/{id}/progress` | §3.5 | contoh | Rincian pengajuan | `routes/reviewRequests.ts` | Data contoh membaca status pengajuan dari backend dan melaporkan semua tahap `menunggu`, `run_id: null`. Polling 5 detik selama `menunggu_review`/`dalam_proses`, berhenti bila endpoint error. |
| `GET /review-requests/{id}/result` | §3.6.3 | asli | Rincian, verifikasi | – | Belum ada isinya sampai pipeline backend menulis hasil. |
| `PATCH /review-requests/{id}/result/final` | §3.6.3 | asli | Verifikasi | – | 409 dibedakan: revisi kedaluwarsa atau status bukan `siap_diverifikasi`. Frontend memuat ulang keduanya. |
| `GET /review-requests/{id}/result/history` | §3.6.3 | asli | Verifikasi | – | – |
| `POST /review-requests/{id}/finalize` | §3.6.3 | asli | Verifikasi | – | |
| `GET /checklists/{id}` | §3.7 | asli | Verifikasi (teks kriteria) | – | Versi yang dipakai hasil reviu, bukan dicari di daftar. |
| `GET /checklist/items` | §3.7.1 | asli | Checklist | – | Semua item checklist yang berlaku; filter, urut kolom, dan halaman dikerjakan di browser. `missing` ditampilkan selama belum aktif. |
| `POST /checklist/items` | §3.7.1 | asli | Checklist | – | Hanya `llm`/`llm_rag`; kategorisasi tidak ditawarkan (ada di halaman Kategori). |
| `PUT /checklist/items/{id}` | §3.7.1 | asli | Checklist | – | Pemeriksaan bawaan → 409; frontend menyembunyikan tombol Ubah-nya. |
| `PATCH /checklist/items/{id}/status` | §3.7.1 | asli | Checklist | – | Pengganti hapus. 409 bila checklist aktif menjadi tidak lengkap; pesannya ditampilkan apa adanya. |
| `PUT /checklist/items/order` | §3.7.1 | asli | Checklist | – | Seluruh `item_id` Screening 1. |
| `GET /categories` | §3.7.2 | asli | Kategori, pengajuan, rincian, daftar, verifikasi | – | Nama kategori di semua halaman. Selama dimuat atau bila gagal, nama awal PRD dipakai; pengajuan baru hanya menawarkan kategori aktif, revisi tetap menampilkan kategori lamanya. |
| `POST /categories` | §3.7.2 | asli | Kategori | – | Tambah kategori aktif sebelum RO Non-Strategis. |
| `PUT /categories/order` | §3.7.2 | asli | Kategori (Atur urutan) | – | Seret atau tombol naik/turun; konfirmasi sebelum disimpan. RO Non-Strategis terkunci di akhir. |
| `PUT /categories/{code}` | §3.7.2 | asli | Kategori | – | Nama, deskripsi, dan daftar kriteria sekaligus. |
| `PATCH /categories/{code}/status` | §3.7.2 | asli | Kategori | – | Menonaktifkan perlu konfirmasi. Sakelar RO Non-Strategis dikunci. |
| `GET /reference-documents` | §3.8 | asli | Dokumen acuan | – | Halaman dokumen: `limit` 50 dan `offset`. |
| `POST /reference-documents` | §3.8 | asli | Dokumen acuan | – | – |
| `POST /reference-documents/{id}/reingest` | §3.8 | asli | Dokumen acuan | – | Tombol Proses ulang hanya untuk dokumen `failed` dan dokumen `active` dengan `needs_reingest`. |
| `PUT /reference-documents/{id}` | §3.8 | asli | Dokumen acuan | – | Tombol Ubah membuka panel berisi field metadata yang sama dengan form unggah, tanpa berkas; tidak ada untuk dokumen yang sedang diproses. Nomor/tahun kosong dikirim `null`. Setelah judul/tahun diubah, baris menampilkan catatan dan tombol Proses ulang (dokumen aktif) agar vektornya ikut diperbarui. |
| `POST /reference-documents/{id}/activate` | §3.8 | asli | Dokumen acuan | – | – |
| `POST /reference-documents/{id}/deactivate` | §3.8 | asli | Dokumen acuan | – | – |
| `DELETE /reference-documents/{id}` | §3.8 | asli | Dokumen acuan | – | Tombol Hapus hanya pada dokumen gagal, dengan konfirmasi. |

Handler berada di `frontend/src/api/mock/`.

## Langkah menyambungkan satu endpoint

1. **Cocokkan backend dengan kontrak.** Periksa path, method, nama field, dan kode status di kolom "Periksa saat menyambung". Bentuk yang dipakai frontend ada di `frontend/src/api/*.ts`; tipe TypeScript-nya sama dengan yang dipakai data contoh.
2. **Hapus handler-nya** dari `frontend/src/api/mock/routes/*.ts`.
3. **Ubah status barisnya di tabel ini menjadi `asli`.** Tes `record.test.ts` gagal bila langkah ini terlewat.
4. **Jalankan pemeriksaan.** Jalankan `npm test`, lalu coba alurnya di `npm run dev`. Tidak ada kode halaman yang perlu diubah.
6. **Setelah semuanya asli,** hapus folder `src/api/mock/`, `src/api/mockFlag.ts`, `src/api/sample.ts` (beserta pemakaiannya di halaman kurasi), cabang `import('./api/mock')` di `src/main.tsx`, dan `scripts/check-no-mock.mjs` beserta pemanggilannya di `package.json`.

Tanpa data contoh (build produksi, atau `VITE_MOCK_API=false`), halaman yang endpoint-nya belum ada menampilkan "Fitur ini menunggu backend." Penentunya `isMissingEndpoint()` di `src/api/errors.ts`, yaitu 404 dengan `detail` persis `"Not Found"` atau 405, jawaban bawaan FastAPI untuk route yang tidak dikenal.

## Asumsi bentuk data

Kontrak belum merinci bagian berikut. Frontend dan data contoh mengikuti model backend; sesuaikan di `frontend/src/api/*.ts` bila backend memutuskan lain.

| Data | Dipakai frontend | Sumber asumsi |
|---|---|---|
| Rincian sampel kurasi | Ringkasan ditambah `input_snapshot, hasil_ai_item, hasil_final_item, note, reviewed_at` | `backend/app/models/curation.py` |
| `input_snapshot` sampel kurasi | `criterion, tor_rab_evidence[], reference_chunks[], checklist_version_id, prompt_version` | PRD FR-SFT-01 |

## Catatan untuk backend

- **Pesan 404 domain harus tetap berbahasa Indonesia.** Frontend menganggap 404 `"Not Found"` (persis) sebagai "endpoint belum ada". Endpoint yang sudah ada jangan menjawab 404 dengan detail `"Not Found"`, supaya tidak tampil sebagai "menunggu backend".
- **409 pada `PATCH .../result/final` punya dua makna.** Maknanya revisi kedaluwarsa, atau status bukan `siap_diverifikasi`. Frontend memuat ulang hasil dan status pengajuan, lalu menampilkan `detail` dari backend apa adanya bila pengajuan sudah tidak bisa diubah.

## Keterbatasan data contoh

- Data per tab: dua pengguna tidak melihat perubahan contoh satu sama lain.
- Progres pipeline selalu "belum dimulai" dan "Coba ulang reviu" selalu ditolak, karena pipeline backend belum ada. Editor verifikasi baru bisa dicoba setelah pipeline menulis hasil reviu.
- Sampel kurasi contoh berasal dari satu pengajuan contoh yang hanya ada di browser.
- Sidik isi (`sha256`) pada data contoh bukan SHA-256 asli; hanya dipakai untuk mendeteksi unggahan ganda.
