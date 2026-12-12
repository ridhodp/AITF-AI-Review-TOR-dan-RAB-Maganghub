# Requirements Document

## Introduction

Sistem Review TOR dan RAB berbasis RAG (Retrieval-Augmented Generation) adalah aplikasi web yang menerima pengajuan program dari Satker (hierarki anggaran Master RO, kategori usulan, PDF TOR dan RAB), menjalankan review berbantuan AI setelah dipicu ROCAN, dan menyediakan verifikasi serta finalisasi oleh ROCAN sebelum hasil disampaikan kepada Satker.

Review terdiri atas: ekstraksi TOR/RAB dan pemeriksaan format/kelengkapan (Lapis A) oleh pipeline Tim 1 dengan fallback Docling kampus; pemeriksaan deterministik berbasis tabel acuan (BAS, SBM, KRO); pemeriksaan substansi berbasis RAG terhadap dokumen acuan; serta verifikasi klaim kategori (Screening 2). Status hasil per item adalah `Sesuai`, `Tidak Sesuai atau perlu revisi`, atau `Terjadi Kesalahan pada proses`.

Dokumen ini diturunkan dari `docs/prd.md` (PRD v2, 27 Oktober 2026). Kontrak API ada di `docs/api/contract.md`. Penanda `[PRD K-nn]`, `[PRD FR-…]`, dan `[PRD OQ-nn]` merujuk keputusan, kebutuhan fungsional, dan pertanyaan terbuka pada PRD.

## Glossary

- **Sistem**: Aplikasi web review TOR dan RAB.
- **TOR**: Terms of Reference / Kerangka Acuan Kerja (KAK).
- **RAB**: Rincian Anggaran Biaya.
- **Satker**: Satuan Kerja pengusul program; akunnya terikat pada satu Unit Eselon I dan satu Unit Eselon II.
- **ROCAN**: Peran reviewer yang memicu review, memverifikasi dan memfinalisasi hasil, serta mengelola checklist, dokumen acuan, tabel acuan, Master RO, dan kurasi data.
- **Super_Admin**: Peran pengelola akun dan peran pengguna.
- **Master_RO**: Master data pilihan dropdown saat Satker mengajukan program: hierarki Program → Kegiatan → KRO → RO beserta Unit Eselon I, Unit Eselon II, dan Prioritas, disimpan per tahun anggaran, satu record per baris dataset RENJA. Bukan dokumen acuan dan bukan CRUD entitas RO tunggal. [PRD K-14]
- **Dataset_Master_RO**: Satu file RENJA yang diimpor untuk satu tahun anggaran; berstatus `draft`, `active`, atau `superseded`.
- **Kategori_Usulan**: Klaim Satker: K1 RO Wajib, K2 RO Prioritas Strategis, K3 RO Strategis/Diskresioner, K4 RO Non-Strategis. [PRD K-04]
- **Screening_1**: Checklist format/kelengkapan, substansi, RAB, dan kesesuaian RAB↔TOR (Bagian I–IV workbook klien).
- **Screening_2**: Verifikasi Kategori_Usulan berdasarkan kriteria sheet `Screening 2 baru` (Kategori 1–4; Kategori 4 fallback). [PRD K-20]
- **Lapis_A**: Pemeriksaan format/kelengkapan berbasis aturan (tanpa AI) yang dijalankan pipeline Tim 1. [PRD K-15]
- **Modul_Tim_1** (`ingestion_tor_rab`): Modul Python in-repo milik Tim 1 (`app.services.ingestion_tor_rab`) yang mengekspor `extract(tor_path, rab_path)` (PDF → JSON ekstraksi + Lapis_A) . `index()` tidak dipanggil (PRD K-27). Dipanggil langsung oleh worker, bukan via HTTP. [PRD K-13]
- **JSON_Ekstraksi**: Keluaran ekstraksi per dokumen yang valid terhadap `docs/api/schemas/team1-extraction.schema.json`. [PRD K-19]
- **Docling**: Layanan konversi/chunking dokumen BTD UGM di `https://dts-lab.web.id/docling`; tidak di-deploy sendiri. [PRD K-03]
- **Fallback_Docling**: Jalur ekstraksi TOR/RAB melalui Docling ketika jalur utama Modul_Tim_1 gagal; dipakai di dalam Modul_Tim_1, bukan oleh orchestrator. [PRD K-17]
- **Dokumen_Acuan**: Dokumen regulasi/kebijakan yang menjadi korpus RAG.
- **Tabel_Acuan**: Tabel terstruktur BAS atau SBM per tahun anggaran yang telah diverifikasi manusia. [PRD K-07, K-08]
- **RAG**: Retrieval-Augmented Generation; sistem mengambil potongan Dokumen_Acuan yang relevan dari Qdrant lalu LLM menilai berdasarkan potongan tersebut dan wajib menyebut sumbernya.
- **Qdrant**: Vector database untuk chunk Dokumen_Acuan.
- **Review_Request**: Pengajuan Satker beserta versinya.
- **Run_Review**: Satu eksekusi pipeline review untuk satu Review_Request.
- **Tahap_Pipeline**: `extraction`, `format_check`, `sectioning`, `reference_table_check`, `retrieval`, `substance_assessment`, `categorization`, `aggregation`.
- **Hasil_AI**: Keluaran asli review; immutable.
- **Hasil_Final**: Hasil setelah diverifikasi/diedit ROCAN.
- **Status_Hasil_Pemeriksaan**: `Sesuai`, `Tidak Sesuai atau perlu revisi`, `Terjadi Kesalahan pada proses`.
- **Sampel_Kurasi**: Pasangan input–Hasil_AI–Hasil_Final per item yang dapat disetujui ROCAN untuk dataset SFT.
- **Golden_Set**: Pasangan TOR/RAB berlabel ahli untuk evaluasi mutu.
- **NIP**: Nomor Induk Pegawai; dipakai sebagai username.

---

## Requirements

### Requirement 1: Autentikasi Pengguna

**User Story:** Sebagai pengguna sistem, saya ingin masuk menggunakan NIP dan kata sandi, agar identitas saya terverifikasi dan saya mendapat akses sesuai peran.

#### Acceptance Criteria

1. WHEN pengguna memasukkan NIP dan kata sandi yang valid, THE Sistem SHALL mengautentikasi pengguna dan menerbitkan access token serta refresh token
2. WHEN pengguna memasukkan NIP atau kata sandi yang tidak valid, THE Sistem SHALL menampilkan pesan kesalahan generik dalam Bahasa Indonesia tanpa mengungkapkan informasi sensitif
3. WHEN pengguna logout atau sesinya dicabut, THE Sistem SHALL menghapus sesi refresh dan frontend SHALL mengarahkan pengguna ke halaman login
4. THE Sistem SHALL menampilkan seluruh antarmuka dalam Bahasa Indonesia
5. THE Sistem SHALL membatasi akses setiap endpoint dan halaman berdasarkan peran (Super_Admin, ROCAN, Satker) di backend, bukan hanya di frontend
6. THE Sistem SHALL menyediakan endpoint profil pengguna aktif (`GET /api/v1/auth/me`) yang memuat peran dan unit

---

### Requirement 2: Manajemen Pengguna oleh Super Admin

**User Story:** Sebagai Super_Admin, saya ingin membuat, mengedit, dan menonaktifkan akun serta menetapkan peran dan unit Satker, agar pengelolaan pengguna terpusat.

#### Acceptance Criteria

1. WHEN Super_Admin membuat akun dengan NIP, nama, kata sandi, dan peran yang valid, THE Sistem SHALL menyimpan dan mengaktifkan akun
2. WHEN Super_Admin mengedit akun, THE Sistem SHALL menyimpan perubahan
3. WHEN Super_Admin menonaktifkan atau menghapus akun, THE Sistem SHALL menonaktifkan akun dan mencabut seluruh sesi aktifnya
4. THE Super_Admin SHALL dapat menetapkan peran Super_Admin, ROCAN, atau Satker
5. WHEN NIP sudah terdaftar, THE Sistem SHALL menolak pembuatan akun duplikat dengan HTTP 409
6. THE Sistem SHALL menampilkan daftar pengguna yang dapat difilter berdasarkan peran
7. WHEN Super_Admin membuat atau mengubah akun ber-peran Satker, THE Sistem SHALL mewajibkan Unit Eselon I dan Unit Eselon II yang dipilih dari daftar unit Dataset_Master_RO aktif dengan pasangan yang konsisten [PRD K-06, FR-USR-03]
8. THE Satker SHALL NOT dapat mengubah unitnya sendiri [PRD K-05]
9. WHEN unit akun Satker diubah, THE Sistem SHALL NOT mengubah snapshot unit pada Review_Request yang sudah diajukan [PRD FR-USR-04]

---

### Requirement 3: Pengajuan Review_Request oleh Satker

**User Story:** Sebagai Satker, saya ingin mengajukan program dengan memilih hierarki anggaran, mengisi judul, deskripsi, dan kategori usulan, serta mengunggah TOR dan RAB, agar pengajuan saya dapat direview.

#### Acceptance Criteria

1. WHEN Satker mengirim pengajuan dengan Tahun Anggaran, baris Master_RO, judul, deskripsi, Kategori_Usulan, TOR PDF, dan RAB PDF yang valid, THE Sistem SHALL menyimpan Review_Request berstatus `menunggu_review` [PRD §7.3]
2. IF berkas TOR atau RAB bukan PDF yang valid (ekstensi, MIME, signature `%PDF-`, tidak kosong), THEN THE Sistem SHALL menolak dengan HTTP 422 dan pesan format yang diterima
3. IF berkas melebihi batas ukuran konfigurasi, THEN THE Sistem SHALL menolak dengan HTTP 413 dan informasi batas ukuran
4. THE Satker SHALL dapat memantau status Review_Request miliknya melalui dasbor
5. WHEN status Review_Request berubah, THE Sistem SHALL mengirim Notifikasi kepada Satker pemilik
6. WHEN Review_Request berstatus `selesai_revisi`, THE Satker SHALL dapat mengunggah TOR dan RAB revisi sebagai resubmisi
7. THE Sistem SHALL membatasi jumlah resubmisi sesuai konfigurasi [PRD OQ-08]
8. WHEN Satker melakukan resubmisi, THE Sistem SHALL membuat versi baru yang terhubung ke versi induk, berstatus `menunggu_review`, dan mempertahankan versi lama
9. THE Sistem SHALL memvalidasi bahwa baris Master_RO yang dipilih ada pada Dataset_Master_RO aktif untuk Tahun Anggaran tersebut, tidak memiliki issue impor, dan Unit Eselon II-nya sama dengan unit akun Satker; selain itu THE Sistem SHALL menolak dengan HTTP 422
10. THE Sistem SHALL menurunkan Unit Eselon I/II, Prioritas, serta kode dan label hierarki dari baris Master_RO dan SHALL NOT menerima nilai tersebut dari client
11. THE Sistem SHALL menyimpan snapshot kode dan label hierarki, unit, prioritas, dan referensi baris Master_RO pada Review_Request [PRD FR-REQ-02]
12. THE Sistem SHALL mewajibkan judul dan deskripsi tidak kosong serta Kategori_Usulan bernilai `K1`, `K2`, `K3`, atau `K4` [PRD K-12, K-04]
13. WHEN pengajuan berhasil disimpan dan ada versi checklist aktif, THE Sistem SHALL langsung memicu review otomatis (enqueue `review_task`) dan mengubah status menjadi `dalam_proses` [PRD K-25]
14. THE Sistem SHALL NOT mengembalikan path storage internal; berkas diunduh melalui endpoint yang memeriksa hak akses

---

### Requirement 4: Pemicuan Otomatis dan Eksekusi Pipeline Review

**User Story:** Sebagai sistem, saya ingin review berjalan otomatis segera setelah Satker mengajukan TOR/RAB (tanpa pemicuan manual ROCAN), agar hasil analisis otomatis cepat tersedia untuk diverifikasi ROCAN. Hasil tetap wajib melewati verifikasi ROCAN sebelum diteruskan ke Satker.

#### Acceptance Criteria

1. WHEN Satker membuat Review_Request (submit) atau melakukan resubmisi dan berkas valid, THE Sistem SHALL langsung mengubah status menjadi `dalam_proses`, membuat Run_Review, dan menjalankan seluruh Tahap_Pipeline secara asinkron memakai versi checklist aktif saat submit — tanpa aksi manual ROCAN
2. IF tidak ada versi checklist aktif saat submit, THEN THE Sistem SHALL membiarkan Review_Request pada `menunggu_review`, tidak membuat Run_Review, dan memberi tahu ROCAN
3. THE Satker SHALL NOT memiliki akses untuk memicu, menunda, atau menghentikan review; ROCAN SHALL dapat memicu ulang hanya untuk Review_Request berstatus `gagal`
4. THE Sistem SHALL mencatat setiap Tahap_Pipeline dengan status (`menunggu`, `berjalan`, `selesai`, `gagal`, `dilewati`), waktu mulai, waktu selesai, dan pesan aman [PRD FR-PIPE-03]
5. THE Sistem SHALL menyediakan progres per Review_Request melalui endpoint yang di-polling frontend; Satker hanya untuk pengajuan miliknya, ROCAN untuk seluruh pengajuan [PRD K-18, FR-PRG-01, FR-PRG-02]
6. THE Sistem SHALL NOT menampilkan persentase atau estimasi waktu selesai tanpa dasar pengukuran [PRD FR-PIPE-05]
7. IF satu item atau satu tahap setelah `extraction` gagal, THEN THE Sistem SHALL memberi item terkait status `Terjadi Kesalahan pada proses` beserta alasan dan melanjutkan tahap lain [PRD FR-PIPE-04]
8. IF Hasil_AI tidak dapat disusun sama sekali (misalnya ekstraksi kedua dokumen gagal termasuk fallback internal modul Tim 1), THEN THE Sistem SHALL mengubah status menjadi `gagal`, mencatat kesalahan, dan memberi tahu ROCAN untuk ditangani manual (memicu ulang atau menyelesaikan manual)
9. WHEN seluruh tahap selesai, THE Sistem SHALL menyimpan Hasil_AI, membuat salinan awal Hasil_Final, mengubah status menjadi `siap_diverifikasi`, dan memberi tahu ROCAN
10. THE Sistem SHALL mencatat pada Run_Review: jalur ekstraksi, versi schema ekstraksi, versi aturan Lapis_A, versi Tabel_Acuan, model LLM, model embedding, dan versi prompt [PRD FR-EXT-09]
11. THE Sistem SHALL mengizinkan ROCAN memicu ulang review hanya dari status `gagal` (`retry-review`); run sebelumnya tetap tersimpan sebagai riwayat

---

### Requirement 5: Verifikasi dan Finalisasi Hasil oleh ROCAN

**User Story:** Sebagai ROCAN, saya ingin memeriksa dan mengedit hasil review AI sebelum mengirimkannya ke Satker, agar hasil akhir mencerminkan penilaian profesional.

#### Acceptance Criteria

1. THE Sistem SHALL menampilkan Hasil_AI per item checklist, dikelompokkan per bagian (Lapis_A/format, tabel acuan, substansi, Screening_2), beserta bukti dan halaman [PRD FR-VER-02]
2. THE Sistem SHALL NOT mengubah Hasil_AI setelah disimpan
3. WHEN ROCAN menyimpan perubahan, THE Sistem SHALL menyimpannya ke Hasil_Final dengan nomor revisi yang bertambah
4. THE Sistem SHALL mencatat riwayat setiap perubahan Hasil_Final (pengubah, waktu, nilai lama, nilai baru, alasan) dan mewajibkan alasan bila status item berubah [PRD FR-VER-01]
5. IF ROCAN menyimpan dengan nomor revisi yang sudah tidak berlaku, THEN THE Sistem SHALL menolak dengan HTTP 409
6. WHEN ROCAN memfinalisasi, THE Sistem SHALL mewajibkan keputusan (`selesai_revisi` atau `selesai_disetujui`) dan kategori final, lalu mengubah status Review_Request sesuai keputusan
7. WHEN ROCAN memfinalisasi, THE Sistem SHALL mengirim Notifikasi in-app dan email kepada Satker
8. THE Sistem SHALL NOT menampilkan hasil kepada Satker sebelum finalisasi; setelah finalisasi Satker hanya melihat Hasil_Final [PRD FR-VER-03]

---

### Requirement 6: Manajemen Dokumen Acuan dan Ingestion

**User Story:** Sebagai ROCAN, saya ingin mengunggah dan mengelola dokumen acuan, agar substansi TOR dapat diperiksa terhadap regulasi yang berlaku.

#### Acceptance Criteria

1. WHEN ROCAN mengunggah Dokumen_Acuan (PDF atau XLSX) beserta metadata (judul, jenis, nomor, tahun berlaku, status keberlakuan), THE Sistem SHALL menyimpan berkas dengan status `pending` dan memulai ingestion asinkron [PRD K-02, §7.7]
2. WHEN ingestion berhasil, THE Sistem SHALL menyimpan chunk beserta provenance (dokumen, halaman, section, jenis, tahun, status) ke Qdrant dan mengubah status menjadi `active` [PRD FR-DOC-05]
3. THE Sistem SHALL menampilkan status ingestion (`pending`, `processing`, `active`, `failed`, `inactive`) setiap Dokumen_Acuan
4. IF ingestion gagal, THEN THE Sistem SHALL mengubah status menjadi `failed`, mencatat pesan aman, dan memberi tahu ROCAN
5. THE Sistem SHALL menampilkan daftar Dokumen_Acuan beserta status, jumlah chunk, dan tanggal
6. THE ROCAN SHALL dapat menonaktifkan dan mengaktifkan kembali Dokumen_Acuan tanpa menghapus data; chunk dokumen nonaktif SHALL NOT diambil retrieval
7. WHEN berkas dengan checksum yang sama diunggah ulang, THE Sistem SHALL NOT membuat chunk ganda dan SHALL mengembalikan HTTP 409 dengan ID dokumen yang ada [PRD FR-DOC-06]
8. THE ROCAN SHALL dapat memicu ulang ingestion; chunk lama diganti setelah ingestion baru berhasil
9. THE Sistem SHALL NOT memasukkan TOR/RAB yang sedang direview ke koleksi Dokumen_Acuan [PRD FR-RAG-05]

---

### Requirement 7: Manajemen Checklist Manual oleh ROCAN

**User Story:** Sebagai ROCAN, saya ingin memasukkan dan mengelola checklist secara manual, agar kriteria review aktif sesuai standar yang disepakati.

#### Acceptance Criteria

1. THE Sistem SHALL mengizinkan hanya ROCAN membuat, mengedit, dan mengaktifkan versi checklist; peran lain menerima HTTP 403
2. THE ROCAN SHALL dapat membuat versi checklist dan memasukkan item secara manual tanpa workbook XLSX
3. SETIAP item SHALL memiliki ID internal stabil, kode tampilan klien bila ada, bagian, jenis pemeriksaan (`format_completeness`, `substance`, `tor_rab_alignment`, `reference_table`, `categorization`), metode (`rule`, `lookup`, `llm_rag`, `llm`, `manual`), pelaksana (`team1_lapis_a` atau `app`), teks kriteria, instruksi/kriteria lulus, dan relasi parent/sub-item bila ada [PRD FR-CHK-02]
4. Field bukti, provenance, sumber ketentuan, dan feedback SHALL ditentukan per item; sistem SHALL NOT mewajibkan field bukti seragam
5. WHEN versi checklist diaktifkan, THE Sistem SHALL memakai versi tersebut untuk review berikutnya dan memastikan hanya satu versi aktif
6. THE Sistem SHALL menyimpan riwayat versi agar review terdahulu tetap terhubung ke versi yang dipakai; versi yang sudah dipakai review SHALL NOT diubah item-nya
7. Impor/parser XLSX checklist SHALL NOT menjadi requirement MVP
8. THE Sistem SHALL menolak item ber-pelaksana `team1_lapis_a` yang jenisnya bukan `format_completeness`, dan item `reference_table` yang metodenya bukan `lookup`
9. Screening_2 SHALL berisi tepat satu item `categorization`; Screening_1 SHALL NOT berisi item `categorization`

**Catatan sumber checklist:** Workbook `Checklist Reviu Analisis (1) (2).xlsx`: sheet `Screening satu` (Bagian I–IV) dan `Screening 2 baru` (4 kriteria). Sheet `Screening 2` versi lama (12 kriteria) tidak dipakai [PRD K-20]. Gunakan kode sub-checklist sebagaimana tertulis (termasuk II.B.1/II.B.2).

---

### Requirement 8: Master RO (Master Pilihan Dropdown Pengajuan)

**User Story:** Sebagai ROCAN, saya ingin mengimpor dataset RENJA per tahun anggaran, dan sebagai Satker saya ingin memilih Program → Kegiatan → KRO → RO secara bertingkat sesuai unit saya, agar pengajuan memakai data anggaran resmi.

#### Acceptance Criteria

1. WHEN ROCAN mengimpor file RENJA (CSV atau XLSX) untuk satu Tahun Anggaran, THE Sistem SHALL menyimpan Dataset_Master_RO berstatus `draft` dengan satu record per baris dan kolom `program`, `unit_eselon1`, `kegiatan`, `unit_eselon2`, `prioritas_check`, `kro`, `ro` [PRD FR-MRO-01]
2. IF kolom wajib tidak ada, THEN THE Sistem SHALL menolak impor dengan HTTP 422
3. THE Sistem SHALL memisahkan kode dan label pada tanda hubung pertama, mempertahankan nilai mentah, memangkas spasi, dan menyimpan kode sebagai string tanpa kehilangan nol di depan [PRD FR-MRO-02]
4. THE Sistem SHALL melaporkan baris dengan nilai kosong, kombinasi hierarki duplikat, metadata tidak konsisten, dan kode yang tidak dapat diurai, tanpa membuangnya diam-diam; baris ber-issue SHALL NOT tampil sebagai pilihan dropdown [PRD FR-MRO-03]
5. WHEN ROCAN mengaktifkan Dataset_Master_RO, THE Sistem SHALL menjadikan dataset aktif sebelumnya untuk tahun yang sama `superseded`; dataset tahun lain SHALL NOT berubah [PRD FR-MRO-06]
6. THE Sistem SHALL menyediakan daftar Tahun Anggaran yang memiliki dataset aktif, serta daftar Program, Kegiatan per Program, KRO per Kegiatan, dan RO per KRO; setiap level menerima seluruh kode induknya karena kode KRO dan RO hanya unik di dalam induknya [PRD FR-MRO-04, FR-MRO-05, K-09]
7. WHEN pengguna ber-peran Satker meminta daftar dropdown, THE Sistem SHALL memfilter hasil pada level baris berdasarkan Unit Eselon II akun [PRD K-05]
8. THE Sistem SHALL menyediakan daftar pasangan Unit Eselon I/II dari dataset aktif untuk Super_Admin dan ROCAN
9. THE Sistem SHALL mempertahankan referensi dan snapshot baris pada Review_Request lama ketika dataset baru diaktifkan
10. Route CRUD RO tunggal lama (`/api/master-ro`) SHALL dihapus setelah frontend memakai endpoint master-data

---

### Requirement 9: Notifikasi

**User Story:** Sebagai pengguna sistem, saya ingin menerima notifikasi saat terjadi perubahan yang relevan, agar saya dapat merespons tepat waktu.

#### Acceptance Criteria

1. WHEN status Review_Request berubah, THE Sistem SHALL membuat Notifikasi in-app untuk pengguna yang relevan
2. WHEN Hasil_Final difinalisasi, THE Sistem SHALL mengirim email ke alamat Satker yang terdaftar [PRD K-10; provider SMTP PRD OQ-09]
3. WHEN ingestion Dokumen_Acuan selesai atau gagal, THE Sistem SHALL membuat Notifikasi in-app untuk ROCAN pengunggah
4. THE Sistem SHALL menampilkan daftar dan jumlah Notifikasi yang belum dibaca
5. WHEN pengguna membuka Notifikasi, THE Sistem SHALL menandainya sudah dibaca
6. WHEN review mencapai `siap_diverifikasi` atau `gagal`, THE Sistem SHALL membuat Notifikasi in-app untuk ROCAN

---

### Requirement 10: Pemeriksaan Format/Kelengkapan (Lapis A)

**User Story:** Sebagai ROCAN, saya ingin hasil pemeriksaan format/kelengkapan dari pipeline Tim 1 tergabung ke hasil review, agar seluruh item checklist format terlapor dalam satu tempat.

#### Acceptance Criteria

1. WHEN Tahap_Pipeline `format_check` dijalankan dan `extract()` mengembalikan `format_check` (jalur utama Modul_Tim_1), THE Sistem SHALL mengambil hasil Lapis_A dan memvalidasinya terhadap `docs/api/schemas/team1-format-check.schema.json` [PRD K-15, FR-EXT-05; format PRD OQ-04]
2. THE Sistem SHALL memetakan `item_code` hasil Lapis_A ke `display_code` item checklist aktif yang ber-pelaksana `team1_lapis_a`
3. IF item checklist `team1_lapis_a` tidak ada pada hasil Lapis_A, THEN THE Sistem SHALL memberinya status `Terjadi Kesalahan pada proses` dengan alasan
4. WHEN jalur Fallback_Docling dipakai, THE Sistem SHALL menandai tahap `format_check` sebagai `dilewati` dan memberi item `team1_lapis_a` status `Terjadi Kesalahan pada proses` dengan alasan "Hasil Lapis A tidak tersedia (jalur fallback)" [PRD FR-EXT-08, OQ-06]
5. THE Sistem SHALL menghasilkan tepat satu Status_Hasil_Pemeriksaan per item; `Tidak Sesuai atau perlu revisi` berarti dokumen tidak memenuhi kriteria, `Terjadi Kesalahan pada proses` hanya untuk kegagalan teknis atau bahan pemeriksaan tidak tersedia
6. THE Sistem SHALL menyertakan penjelasan dan bukti (dokumen, halaman, blok/tabel, kutipan) sesuai instruksi item

---

### Requirement 11: Pemeriksaan Substansi Berbasis RAG

**User Story:** Sebagai ROCAN, saya ingin sistem menilai substansi TOR terhadap kriteria checklist dan dokumen acuan, dengan bukti yang dapat ditelusuri.

#### Acceptance Criteria

1. WHEN item substansi dinilai, THE Sistem SHALL menemukan bagian TOR/RAB yang relevan dan, bila item mensyaratkan rujukan, mengambil chunk Dokumen_Acuan aktif dari Qdrant dengan filter status, jenis, dan tahun [PRD FR-RAG-01]
2. THE Sistem SHALL menilai berdasarkan rubrik item; LLM hanya boleh merujuk potongan yang diberikan [PRD FR-RAG-02]
3. THE Sistem SHALL menghasilkan satu Status_Hasil_Pemeriksaan per item
4. THE Sistem SHALL memvalidasi schema keluaran LLM, nilai status, dan keberadaan setiap kutipan pada sumber yang dirujuk; keluaran yang gagal validasi SHALL diberi status `Terjadi Kesalahan pada proses` [PRD FR-RAG-03]
5. IF retrieval atau penilaian gagal secara teknis, THEN THE Sistem SHALL mencatat kegagalan proses, bukan verdict substantif
6. Penyebutan nama regulasi di checklist SHALL NOT dianggap bukti; bukti harus berasal dari Dokumen_Acuan aktif [PRD FR-RAG-04]

---

### Requirement 12: Screening 2 — Verifikasi Klaim Kategori

**User Story:** Sebagai ROCAN, saya ingin sistem memverifikasi kategori usulan yang diklaim Satker, agar penetapan kategori final didukung bukti.

#### Acceptance Criteria

1. WHEN tahap `categorization` dijalankan, THE Sistem SHALL menilai TOR terhadap kriteria sheet `Screening 2 baru` dan menghasilkan satu rekomendasi K1–K4 beserta alasan dan bukti [PRD FR-S2-02]
2. Kategori K4 SHALL menjadi fallback bila kriteria K1–K3 tidak terpenuhi
3. THE Sistem SHALL membandingkan rekomendasi dengan Kategori_Usulan: status `Sesuai` bila sama, `Tidak Sesuai atau perlu revisi` bila berbeda, `Terjadi Kesalahan pada proses` bila gagal dinilai [PRD FR-S2-03]
4. THE Sistem SHALL menampilkan Prioritas dari Master_RO sebagai konteks tanpa otomatis menentukan kategori [PRD FR-S2-04]
5. THE ROCAN SHALL menetapkan kategori final saat finalisasi [PRD FR-S2-05]

---

### Requirement 13: Pemantauan dan Riwayat Review

**User Story:** Sebagai pengguna sistem, saya ingin melihat riwayat dan status review sesuai peran saya.

#### Acceptance Criteria

1. THE Satker SHALL dapat melihat daftar Review_Request miliknya beserta status terkini
2. THE ROCAN SHALL dapat melihat seluruh Review_Request dengan filter status, tahun anggaran, Program, Kegiatan, KRO, RO, Kategori_Usulan, dan rentang tanggal
3. WHEN Satker membuka Review_Request yang telah difinalisasi, THE Sistem SHALL menampilkan Hasil_Final yang dapat diunduh
4. THE Sistem SHALL menyimpan seluruh rantai versi resubmisi untuk audit
5. WHEN ROCAN membuka detail Review_Request, THE Sistem SHALL menampilkan Hasil_AI dan Hasil_Final berdampingan
6. IF Satker mengakses Review_Request milik Satker lain, THEN THE Sistem SHALL mengembalikan HTTP 404

---

### Requirement 14: Vocabulary Status Hasil Pemeriksaan

#### Acceptance Criteria

1. Setiap item hasil review SHALL memiliki tepat satu status: `Sesuai`, `Tidak Sesuai atau perlu revisi`, atau `Terjadi Kesalahan pada proses`
2. Sistem SHALL menggunakan nilai persis tersebut pada API dan penyimpanan
3. Status `Terjadi Kesalahan pada proses` SHALL mewakili kegagalan teknis atau bahan pemeriksaan yang tidak tersedia, bukan ketidaksesuaian dokumen
4. Sistem SHALL mencatat alasan kesalahan yang aman secara terpisah dari penjelasan verdict
5. Field bukti SHALL mengikuti kebutuhan item checklist; tidak ada satu set bukti seragam untuk semua item
6. Status pengajuan, status hasil item, kategori, dan status tahap pipeline SHALL disimpan sebagai domain enum terpisah

---

### Requirement 15: Ingestion dan Chunking melalui Docling

#### Acceptance Criteria

1. THE Sistem SHALL memanggil Docling kampus sebagai layanan HTTP eksternal dan SHALL NOT men-deploy Docling sendiri [PRD K-03]
2. Ingestion Dokumen_Acuan SHALL memakai `POST /v1/chunk/hierarchical/file` atau varian async untuk dokumen besar; endpoint `chunk/hybrid/*` SHALL NOT dipakai [PRD FR-DOC-03]
3. IF jumlah chunk hasil Docling nol, THEN THE Sistem SHALL menandai ingestion `failed` tanpa indexing parsial [PRD FR-DOC-04]
4. Worker yang melakukan polling ke Docling SHALL memberi jeda 2–5 detik antar-pemeriksaan [PRD FR-PRG-03]
5. Timeout di sisi aplikasi SHALL NOT dianggap kegagalan job Docling; worker SHALL memeriksa status task sebelum mengirim ulang
6. Model embedding dan parameter indeks SHALL ditetapkan sebelum implementasi ingestion dinyatakan selesai [PRD OQ-02]
7. Parameter dan schema respons Docling SHALL diverifikasi terhadap `https://dts-lab.web.id/docling/docs` dan respons nyata
8. IF Docling tidak mendukung format berkas (misalnya XLSX), THEN THE Sistem SHALL mencatat ingestion `failed` dengan pesan jelas [PRD FR-DOC-07, OQ-12]

---

### Requirement 16: Integrasi Modul Ingestion TOR/RAB Tim 1 (in-repo) dan Fallback Docling

**User Story:** Sebagai sistem, saya ingin memperoleh ekstraksi TOR/RAB dari modul Tim 1 yang berada di dalam repo (dipanggil langsung sebagai fungsi), dan tetap dapat berjalan ketika jalur ekstraksi utama gagal melalui fallback internal modul tersebut.

#### Acceptance Criteria

1. THE Sistem SHALL memperoleh ekstraksi TOR/RAB dengan memanggil fungsi `extract(tor_path, rab_path)` dari modul `app.services.ingestion_tor_rab` (kode Tim 1, in-repo), bukan melalui HTTP [PRD FR-EXT-01; `docs/api/contract.md` §4]
2. WHEN tahap `extraction` dijalankan, THE Sistem SHALL memanggil `extract()` sekali dalam satu Run_Review dan SHALL NOT memanggil `index()`; TOR/RAB tidak di-embed atau disimpan di Qdrant [PRD K-13, K-27]
3. THE Sistem SHALL memvalidasi `extracted["tor"]` dan `["rab"]` terhadap schema, versi mayor `schema_version`, kesesuaian jenis dokumen, dan hash berkas; JSON yang tidak valid SHALL ditolak dan item terkait diberi `Terjadi Kesalahan pada proses` [PRD FR-EXT-03]
4. THE Sistem SHALL menghormati aturan kontrak: `peringatan` wajib ada; nomor halaman adalah halaman fisik; tabel dengan `jumlah_kolom_konsisten=false` tidak dipakai untuk keputusan otomatis; dokumen `TIDAK_DIKENALI` menghentikan pemrosesan dokumen tersebut [PRD FR-EXT-04]
5. THE pemilihan jalur ekstraksi utama vs Fallback_Docling SHALL menjadi tanggung jawab internal modul `ingestion_tor_rab`; backend hanya menerima hasil akhir `extract()` [PRD K-17; kriteria final PRD OQ-05]
6. Kegagalan karena isi dokumen (`TIDAK_DIKENALI`/konten) SHALL NOT dianggap error sistem; item terkait diberi `Terjadi Kesalahan pada proses`
7. Fallback_Docling internal modul SHALL menghasilkan JSON yang valid terhadap schema ekstraksi; bagian yang tidak dapat dihasilkan setara (misalnya `tanda_tangan[]`) SHALL dicatat di `peringatan[]`, bukan dikarang [PRD FR-EXT-07]
8. IF `extract()` melempar exception atau kedua dokumen gagal, THEN THE Sistem SHALL menandai Run_Review `gagal` dan memberi tahu ROCAN (lihat Requirement 4 kriteria 8)
9. THE Sistem SHALL NOT meneruskan identitas pengguna (NIP, nama, email) ke modul `ingestion_tor_rab`
10. THE dependensi Python modul Tim 1 SHALL dideklarasikan di `requirements.txt` backend; antarmuka `extract`/`index` adalah kontrak antar-tim [PRD OQ-03]

---

### Requirement 17: Tabel Acuan BAS/SBM dan Pemeriksaan Deterministik

**User Story:** Sebagai ROCAN, saya ingin item BAS, SBM, KRO, dan rasio biaya diperiksa dengan tabel terverifikasi, agar hasilnya deterministik dan dapat diaudit.

#### Acceptance Criteria

1. THE ROCAN SHALL dapat mengekstrak tabel kandidat dari PDF sumber melalui Docling dan mengunduhnya sebagai CSV untuk diverifikasi [PRD K-08, §7.8]
2. THE ROCAN SHALL dapat mengimpor tabel yang telah diverifikasi sebagai Tabel_Acuan berversi per jenis (`bas`, `sbm`) dan tahun anggaran, dengan dokumen sumber dan halaman per baris [PRD FR-TBL-02]
3. Hanya satu versi Tabel_Acuan aktif per jenis dan tahun; versi yang belum diverifikasi atau memiliki error validasi SHALL NOT dipakai pemeriksaan [PRD FR-TBL-04]
4. Item ber-jenis `reference_table` SHALL dinilai dengan lookup dan perhitungan oleh kode program, bukan LLM [PRD FR-TBL-01]
5. Referensi KRO/RO SHALL memakai Master_RO tahun anggaran pengajuan
6. IF angka RAB berasal dari tabel ekstraksi berkualitas rendah, THEN item terkait SHALL diberi status `Terjadi Kesalahan pada proses` dengan alasan [PRD FR-TBL-05]
7. Setiap hasil perhitungan SHALL menampilkan komponen, rumus, nilai, dan sumber angka [PRD FR-TBL-07]
8. IF definisi komponen biaya pendukung atau denominator rasio 30% belum ditetapkan, THEN item rasio SHALL diberi status `Terjadi Kesalahan pada proses` dengan alasan [PRD FR-TBL-06, OQ-10]

---

### Requirement 18: Pipeline Data SFT (Pengumpulan dan Kurasi) (DIKELUARKAN dari MVP, PRD K-31)

**User Story:** Sebagai ROCAN, saya ingin mengkurasi hasil review yang telah difinalisasi menjadi dataset, agar tersedia data untuk SFT pada fase berikutnya.

#### Acceptance Criteria

1. WHEN Review_Request difinalisasi, THE Sistem SHALL membuat Sampel_Kurasi per item berisi input (potongan bukti, potongan acuan, kriteria, versi checklist, versi prompt), Hasil_AI item, dan Hasil_Final item, berstatus `pending` [PRD FR-SFT-01]
2. THE ROCAN SHALL dapat menyetujui atau menolak Sampel_Kurasi; hanya sampel `approved` yang masuk ekspor [PRD FR-SFT-02]
3. THE Sistem SHALL menghasilkan ekspor berversi (JSONL + manifest dengan hash dan tanggal) dan menyamarkan data pribadi seperti NIP dan nama pada data tanda tangan [PRD FR-SFT-03]
4. Training model SHALL NOT dilakukan dalam MVP [PRD K-10, FR-SFT-04]

---

### Requirement 19: Golden Set dan Evaluasi (DIKELUARKAN dari MVP, PRD K-31)

**User Story:** Sebagai Tim 2, saya ingin mengukur mutu sistem terhadap label ahli, agar klaim mutu didukung data.

#### Acceptance Criteria

1. Golden_Set SHALL disusun dari `dokumen-pendukung/8. Pasangan TOR dan RAB/` (6 pasangan lengkap; subfolder `6_` hanya TOR/KAK) [PRD FR-EVAL-01, FR-EVAL-02]
2. Label SHALL disusun Tim 2 memakai checklist aktif dan diverifikasi ROCAN/klien; label yang belum diverifikasi SHALL NOT dipakai untuk klaim mutu [PRD K-11, FR-EVAL-03]
3. Evaluasi SHALL dijalankan sebagai skrip offline yang melaporkan metrik per tahap: ekstraksi, retrieval, pemeriksaan deterministik, substansi, Screening_2, ketepatan kutipan, latensi, dan tingkat kegagalan [PRD FR-EVAL-04]
4. Golden_Set SHALL NOT dipakai sebagai data training [PRD FR-EVAL-05]

---

### Requirement 20: Versi API dan Kontrak

#### Acceptance Criteria

1. Seluruh endpoint publik SHALL berada di bawah `/api/v1`, termasuk health dan dokumentasi; alias `/health` tanpa versi boleh dipertahankan untuk probe internal [PRD K-22]
2. Request/response SHALL mengikuti `docs/api/contract.md`; perubahan kontrak SHALL dicatat di kontrak sebelum implementasi
3. Error SHALL berbentuk `{"detail": ...}` dengan pesan Bahasa Indonesia
4. Identitas pengguna SHALL diambil dari token, tidak dari body request
5. `docs/api/runtime-status.md` SHALL diperbarui setiap kali satu grup endpoint dimigrasikan dan lulus tes
