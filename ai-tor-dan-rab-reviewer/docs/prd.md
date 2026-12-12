# Product Requirements Document (PRD) v2

## Sistem Review TOR dan RAB Berbasis RAG

| Atribut | Nilai |
|---|---|
| Versi | 2.1 (draft untuk persetujuan) |
| Tanggal | 1 November 2026 (v2.0: 27 Okt 2026) |
| Pemilik dokumen | Tim 2 |
| Status | Landasan utama pengembangan. Menggantikan dokumen pada §21. |
| Posisi terhadap `.kiro` | PRD v2 menjadi acuan utama. `.kiro/specs/tor-rab-review-system/*` telah diselaraskan dengan PRD v2 pada 27 Oktober 2026 atas izin pemilik produk. Perubahan PRD berikutnya wajib diikuti penyelarasan `.kiro` dengan izin. |
| Dokumen terkait | Kontrak API: `docs/api/contract.md`; status runtime: `docs/api/runtime-status.md`; indeks dokumen: `docs/README.md`. |

### Konvensi penandaan

Agar asal setiap pernyataan dapat ditelusuri, dokumen ini memakai penanda berikut:

- **[K-nn]** — keputusan yang telah ditetapkan pemilik produk (daftar lengkap di §19).
- **[Fakta]** — fakta yang terbaca langsung dari dokumen/data sumber, dengan rujukan file.
- **[Usulan]** — rancangan engineering Tim 2 yang belum disetujui secara eksplisit; boleh diubah tanpa mengubah keputusan produk.
- **[OQ-nn]** — pertanyaan terbuka yang harus dijawab sebelum fitur terkait dinyatakan selesai (§17).

---

## 1. Ringkasan Produk

Sistem Review TOR dan RAB adalah aplikasi web untuk:

1. menerima pengajuan program dari Satuan Kerja (Satker) berupa hierarki anggaran, kategori usulan, serta berkas PDF Terms of Reference (TOR) dan Rincian Anggaran Biaya (RAB);
2. menjalankan review otomatis berbantuan AI setelah dipicu oleh ROCAN, yang terdiri atas pemeriksaan format/kelengkapan, pemeriksaan substansi berbasis Retrieval-Augmented Generation (RAG) terhadap dokumen acuan, pemeriksaan berbasis tabel acuan (BAS, SBM, KRO), dan verifikasi klaim kategori (Screening 2);
3. menyediakan ruang verifikasi bagi ROCAN untuk memeriksa, mengoreksi, dan memfinalisasi hasil. Satker dapat membaca hasil AI sejak review selesai (belum diverifikasi); hasil final menggantikannya setelah ROCAN memfinalisasi. **[K-32]**

Hasil AI selalu berstatus rekomendasi. Keputusan akhir berada pada ROCAN. Sistem menjaga jejak audit dengan memisahkan hasil AI asli (Hasil_AI, tidak dapat diubah) dari hasil final yang diedit manusia (Hasil_Final).

## 2. Latar Belakang dan Masalah

- Pemeriksaan TOR/RAB mencakup kelengkapan format, kualitas substansi, keselarasan dengan kebijakan (RPJMN, Renstra, RKP, PKPN, direktif), kesesuaian TOR↔RAB, kepatuhan terhadap Bagan Akun Standar (BAS) dan Standar Biaya Masukan (SBM), serta kategorisasi urgensi RO. **[Fakta]** Sumber: `dokumen-pendukung/Checklist Reviu Analisis (1) (2).xlsx`, sheet `Screening satu` dan `Screening 2 baru`.
- Pemeriksaan manual berulang, memerlukan rujukan ke banyak regulasi, dan sulit dijaga konsistensinya antar-reviewer.
- Sistem ditujukan meningkatkan konsistensi, kecepatan, dan keterlacakan bukti; bukan menggantikan penilaian profesional ROCAN.

## 3. Tujuan dan Bukan Tujuan

### 3.1 Tujuan MVP

1. Memusatkan pengajuan, dokumen, status, hasil review, dan notifikasi dalam satu aplikasi.
2. Menjalankan review checklist secara otomatis dengan bukti yang dapat ditelusuri (dokumen, halaman, kutipan) untuk setiap temuan.
3. Menyediakan RAG atas korpus dokumen acuan yang dikelola ROCAN. **[K-02]**
4. Menyediakan pemeriksaan deterministik berbasis tabel acuan terstruktur (BAS, SBM, KRO). **[K-07]**
5. Menyediakan alur verifikasi ROCAN, finalisasi, notifikasi, dan resubmisi.

### 3.2 Bukan tujuan MVP

- Menggantikan keputusan ROCAN. Hasil AI yang belum diverifikasi boleh dibaca Satker dengan penanda "belum diverifikasi", tetapi keputusan dan kategori final hanya dari ROCAN. **[K-32]**
- Melatih (training) SFT/LoRA, membuat pipeline data kurasi, dan evaluasi golden set. SFT dilakukan terpisah oleh Tim A dan Tim B; evaluasi menyusul di luar MVP. **[K-31]**
- Men-deploy atau mengoperasikan layanan Docling sendiri. **[K-03]**
- Membangun logika ekstraksi TOR/RAB + Lapis A; logika itu milik Tim 1 (kini sebagai modul in-repo `ingestion_tor_rab` yang diisi Tim 1). **[K-26]**
- Menyatakan akurasi sistem tanpa evaluasi pada golden set yang telah diverifikasi.
- Impor/parser checklist dari XLSX; checklist dikelola manual oleh ROCAN.

## 4. Istilah

| Istilah | Definisi dalam proyek ini |
|---|---|
| TOR | Terms of Reference / Kerangka Acuan Kerja (KAK) yang diajukan Satker. |
| RAB | Rincian Anggaran Biaya yang menyertai TOR. |
| RAG | Retrieval-Augmented Generation: sebelum LLM menilai, sistem mengambil potongan dokumen acuan yang relevan dari vector database, lalu LLM menilai berdasarkan potongan tersebut dan wajib menyebut sumbernya. |
| Chunk | Potongan teks dokumen yang menjadi satuan pencarian pada RAG. |
| Docling | Pustaka konversi dokumen (PDF → teks/tabel terstruktur). Aplikasi memakainya lewat **Doclingo**, layanan Docling kampus (Biro Transformasi Digital UGM) di `https://dts-lab.web.id/doclingo`. |
| Master RO | Master data pilihan dropdown saat Satker mengajukan program: hierarki Program → Kegiatan → KRO → RO beserta metadata Unit Eselon I dan Unit Eselon II. Satu RO yang dikerjakan beberapa satuan kerja disimpan sebagai satu baris per satuan kerja. Bukan dokumen acuan dan bukan CRUD entitas RO tunggal. **[K-14]** |
| Satker | Satuan Kerja pengusul program. |
| ROCAN | Peran reviewer/verifikator pengajuan. |
| Lapis A | Pemeriksaan format/kelengkapan berbasis aturan (tanpa AI) yang dijalankan pipeline Tim 1. **[K-15]** |
| Screening 1 | Checklist format, substansi, RAB, dan kesesuaian RAB↔TOR (Bagian I–IV workbook). |
| Screening 2 | Pemeriksaan kategorisasi RO: Kategori 1–4, Kategori 4 sebagai fallback. |
| Hasil_AI | Keluaran asli review AI; immutable. |
| Hasil_Final | Hasil yang telah diverifikasi/diedit ROCAN dan dikirim ke Satker. |
| Golden set | Kumpulan pasangan TOR/RAB dengan label hasil checklist yang benar menurut ahli; dipakai mengukur mutu sistem. |
| SFT | Supervised Fine-Tuning: melatih model dengan pasangan input–jawaban benar yang telah dikurasi. |

## 5. Pengguna dan Peran

| Peran | Kebutuhan utama | Hak akses |
|---|---|---|
| Satker | Mengajukan program, memantau progres, membaca hasil final, mengajukan revisi. | Hanya pengajuan, progres, dan hasil miliknya sendiri. Pilihan dropdown dibatasi pada unitnya. **[K-05]** |
| ROCAN | Memicu review, memverifikasi dan memfinalisasi hasil, mengelola checklist, dokumen acuan, dan Master RO (sumber KRO/RO), serta melakukan kurasi data. | Seluruh pengajuan dan progres. |
| Super Admin | Mengelola akun dan peran, termasuk menetapkan Unit Eselon I/II akun Satker. **[K-06]** | CRUD pengguna, menonaktifkan akun, mencabut sesi. |

Seluruh pembatasan akses wajib diterapkan di backend (pemeriksaan ownership dan role), bukan hanya disembunyikan di frontend.

## 6. Ruang Lingkup

### 6.1 Masuk MVP

| Area | Cakupan |
|---|---|
| Autentikasi & akun | Login NIP + kata sandi, refresh token, logout, RBAC, CRUD akun, unit Satker. |
| Master RO | Impor dataset RENJA per tahun anggaran, dropdown cascading, filter per unit Satker. |
| Pengajuan | Form pengajuan, unggah PDF TOR/RAB, resubmisi versi revisi. **[K-10]** |
| Pipeline review | Otomatis saat submit; ekstraksi via modul in-repo Tim 1 (fallback Docling internal); Lapis A dari modul Tim 1; substansi RAG; tabel acuan; Screening 2; progres polling; gerbang verifikasi ROCAN. |
| Dokumen acuan | Unggah oleh ROCAN, konversi via Doclingo, chunking dan embedding di aplikasi, ke Qdrant, retrieval. **[K-02], [K-29]** |
| Tabel acuan | BAS/SBM: JSON statis hasil ekstraksi dan verifikasi Tim 1 (Tim A), lookup oleh modul Tim 1; tidak dikelola lewat aplikasi. KRO dari Master RO. **[K-07], [K-28]** |
| Checklist | CRUD manual ROCAN, versioning, satu versi aktif. |
| Verifikasi | Editor Hasil_Final, finalisasi `selesai_revisi`/`selesai_disetujui`. |
| Notifikasi | In-app; email ke Satker saat hasil final dikirim. **[K-10]** |

### 6.2 Fase 2 (di luar MVP)

- Training SFT/LoRA offline, evaluasi terhadap baseline, dan serving model hasil training.
- Impor checklist dari XLSX.
- Real-time progres (SSE/WebSocket) bila polling terbukti tidak memadai.
- Otomatisasi lanjutan pada item yang dalam MVP tetap memerlukan konfirmasi manusia (misalnya tanda tangan visual).

## 7. Alur Pengguna Utama

### 7.1 Login
1. Pengguna memasukkan NIP dan kata sandi.
2. Backend memvalidasi dan menerbitkan access token serta refresh token.
3. Frontend menerapkan protected route dan menu sesuai peran.
4. Logout atau sesi tidak valid mencabut sesi dan mengarahkan ke halaman login.

### 7.2 Penetapan akun Satker (Super Admin)
1. Super Admin membuat akun Satker dan memilih Unit Eselon I serta Unit Eselon II dari daftar unit pada dataset RENJA. **[K-06]**
2. Unit tersimpan pada profil akun dan tidak dapat diubah oleh Satker. **[K-05]**

### 7.3 Pengajuan program (Satker)

Form terdiri atas tiga bagian (mengacu tampilan "Formulir Terpadu Hierarki Anggaran & Berkas PDF RAB"):

**A. Parameter Hierarki Anggaran RKA-K/L (cascading)**
1. Tahun Anggaran — dropdown, hanya tahun yang memiliki dataset Master RO aktif (saat ini 2026 dan 2027). **[K-09]**
2. Program → Kegiatan → Klasifikasi Rincian Output (KRO) → Rincian Output (RO) — dropdown bertingkat; pilihan anak dibatasi oleh induk, tahun anggaran, dan Unit Eselon II akun Satker. **[K-05]**
3. Unit Eselon I dan Unit Eselon II — ditampilkan read-only dari profil akun. **[K-05]**
4. ~~Prioritas~~ — dihapus (25 Nov 2026) karena tidak dipakai. **[K-04b]**

**B. Klasifikasi dan uraian**
5. Judul/Nama usulan — wajib. **[K-12]**
6. Deskripsi — wajib. **[K-12]**
7. Kategori usulan (klaim Satker) — wajib, salah satu: K1 RO Wajib; K2 RO Prioritas Strategis; K3 RO Strategis/Diskresioner; K4 RO Non-Strategis. **[K-04]**

**C. Berkas**
8. PDF TOR dan PDF RAB — wajib. Validasi: ekstensi `.pdf`, MIME `application/pdf`, signature `%PDF-`, tidak kosong, ukuran maksimum sesuai konfigurasi.

Setelah dikirim:
- Backend memvalidasi ulang seluruh hierarki terhadap Master RO (kombinasi harus ada pada baris dataset dan sesuai unit akun). Nilai Unit Eselon **tidak diterima dari client**; nilainya diturunkan server-side.
- Sistem membuat Review_Request berstatus `menunggu_review`, lalu **otomatis memicu review** (enqueue `review_task`) bila ada checklist aktif. **[K-25]**

### 7.4 Pipeline review (otomatis → sistem)
1. Submit/resubmit yang berhasil langsung meng-enqueue `review_task`; tidak ada aksi "Mulai Review" manual. ROCAN hanya memicu ulang pengajuan `gagal` (`retry-review`). **[K-25]**
2. Status menjadi `dalam_proses`; pipeline asinkron berjalan otomatis tanpa intervensi per tahap:

| Tahap | Pelaksana | Keluaran |
|---|---|---|
| T1 Ekstraksi TOR/RAB | Modul in-repo Tim 1 `extract()` **[K-26]**; fallback Docling internal modul **[K-17]** | JSON ekstraksi per dokumen sesuai Kontrak Data (§10.2), sudah terbagi per bagian (`blok[]`) |
| T2 Lapis A (format/kelengkapan) | Modul in-repo Tim 1 (`extract().format_check`) **[K-15]** | Hasil per item format |
| T3 Sectioning | Aplikasi | Bagian TOR/RAB per item checklist; bagian yang terlalu panjang dipotong, tanpa embedding **[K-27]** |
| T4 Pemeriksaan tabel acuan | Modul Tim 1 (lookup BAS/SBM dari JSON statis) **[K-28]**; Aplikasi (KRO, rasio biaya pendukung) | Hasil item BAS, SBM, KRO, rasio biaya pendukung |
| T5 Retrieval dokumen acuan | Aplikasi (potongan bagian TOR sebagai query ke Qdrant `doc_acuan`) **[K-27]** | Potongan acuan relevan per item substansi |
| T6 Penilaian substansi | Aplikasi (LLM + rubrik) | Hasil item substansi dengan kutipan |
| T7 Screening 2 | Aplikasi (LLM + RAG) | Verifikasi klaim kategori Satker |
| T8 Agregasi | Aplikasi | Hasil_AI lengkap |

3. Setiap tahap mencatat status dan timestamp yang benar-benar terjadi. Frontend memperbarui progres melalui polling berkala. **[K-18]**
4. Bila seluruh tahap selesai, status menjadi `siap_diverifikasi`. Bila terjadi kegagalan yang tidak dapat dipulihkan, status menjadi `gagal` dengan pesan error yang aman ditampilkan.

### 7.5 Verifikasi dan finalisasi (ROCAN)
1. ROCAN melihat Hasil_AI per item beserta bukti, lalu mengedit, menerima, atau mengganti status/alasan per item sebagai Hasil_Final.
2. ROCAN menetapkan kategori final Screening 2.
3. ROCAN memfinalisasi dengan `selesai_revisi` (Satker diminta memperbaiki) atau `selesai_disetujui`.
4. Sistem mengirim notifikasi in-app dan email kepada Satker.
5. Hasil_Final yang telah difinalisasi menjadi hasil akhir bagi Satker.

### 7.6 Resubmisi (Satker)
1. Untuk pengajuan berstatus `selesai_revisi`, Satker mengunggah versi revisi TOR/RAB.
2. Sistem membuat versi baru yang terhubung ke versi induk dan kembali berstatus `menunggu_review`; versi lama tetap tersimpan sebagai riwayat audit.
3. Jumlah resubmisi **tidak dibatasi** (**[K-35]**); ukuran file maks **20 MB** (`MAX_FILE_SIZE_MB=20`).

### 7.7 Pengelolaan dokumen acuan (ROCAN)
1. ROCAN mengunggah dokumen acuan beserta metadata (jenis, judul, nomor, tahun berlaku, status: berlaku/draf/historis).
2. Worker mengirim PDF/DOCX ke Doclingo (PDF di atas 100 halaman dikirim per 100 halaman lalu digabung kembali), memotong hasilnya menjadi chunk di aplikasi dengan provenance (dokumen, halaman, section), membuat embedding, dan menyimpannya di Qdrant. XLSX dibaca langsung di aplikasi. **[K-29]**
3. ROCAN menerima notifikasi saat ingestion selesai atau gagal, serta dapat menonaktifkan dokumen sehingga tidak lagi dipakai retrieval.

### 7.8 Tabel acuan BAS/SBM (statis) **[K-28]**
1. Tim 1 (Tim A) mengekstrak BAS dan SBM sekali menjadi JSON, lalu memverifikasi hasil awalnya terhadap PDF sumber. **[K-08]**
2. File JSON disimpan di VPS di luar folder repo, di-mount read-only ke backend dan worker, dan tidak masuk git (isinya dari dokumen pendukung). Checksum file dicatat pada metadata Run_Review (`reference_table_versions[]`).
3. Tahap T4 memanggil fungsi lookup modul Tim 1 dengan file tersebut dan tahun anggaran. Tidak ada fitur menambah atau mengganti tabel lewat aplikasi; SBM tahun anggaran baru berarti file baru dari tim pengembang.

## 8. Kebutuhan Fungsional

### 8.1 Autentikasi dan keamanan
- FR-AUTH-01 Login dengan NIP dan kata sandi; pesan gagal generik berbahasa Indonesia.
- FR-AUTH-02 Refresh token dengan rotasi; logout mencabut sesi.
- FR-AUTH-03 RBAC pada seluruh endpoint dan route frontend.
- FR-AUTH-04 Penonaktifan akun mencabut seluruh sesi aktif akun tersebut.
- FR-AUTH-05 Token access disimpan di localStorage; refresh token juga di localStorage. Upgrade ke httpOnly cookie dipertimbangkan Fase 2.
- FR-AUTH-06 Setiap pengguna dapat mengubah kata sandinya sendiri dengan memasukkan kata sandi saat ini; sesi di perangkat lain dicabut (K-30).

### 8.2 Manajemen akun
- FR-USR-01 Daftar pengguna dengan filter peran; buat, edit, nonaktifkan.
- FR-USR-02 NIP unik.
- FR-USR-03 Akun Satker wajib memiliki Unit Eselon I dan Unit Eselon II yang dipilih dari daftar unit Master RO. **[K-06]**
- FR-USR-04 Perubahan unit akun tidak mengubah unit yang tercatat pada pengajuan lama (snapshot pada pengajuan). **[Usulan]**

### 8.3 Master RO
- FR-MRO-01 Master RO disimpan per tahun anggaran, satu record per baris dataset RENJA, dengan kolom: program, unit_eselon1, kegiatan, unit_eselon2, prioritas_check, kro, ro. **[Fakta]** Kolom tersebut terbaca pada `dokumen-pendukung/Daftar RO, KRO, Program/laporan_renja_2026(Laporan RENJA KL).csv` dan `laporan_renja_2027.xlsx`.
- FR-MRO-02 Nilai sumber berbentuk "kode-nama" (contoh: `059.GH-Program Komunikasi Publik dan Media`, `4511-Implementasi Undang-Undang Keterbukaan Informasi Publik`, `001-Rekomendasi hasil Survey Indeks Keterbukaan Informasi Publik`). Saat impor, sistem memisahkan kode dan label pada tanda hubung pertama, mempertahankan nilai mentah, memangkas spasi, dan menjaga kode sebagai string (nol di depan tidak boleh hilang).
- FR-MRO-03 Validasi impor wajib melaporkan, bukan diam-diam membuang: baris dengan kolom kosong, kombinasi hierarki duplikat, dan inkonsistensi metadata. **[Fakta]** Pada dataset 2026 (431 baris) terdapat 4 kombinasi Program/Kegiatan/KRO/RO duplikat dan 5 baris tanpa nilai unit_eselon2/KRO/RO. Pada dataset 2027 (503 baris berisi) setidaknya baris pertama tidak memiliki unit_eselon2/KRO/RO; dataset 2027 belum divalidasi penuh.
- FR-MRO-04 Kode RO hanya unik di dalam KRO-nya (contoh: `001` muncul di banyak KRO), sehingga identitas pilihan RO adalah kombinasi lengkap hierarki, bukan kode RO saja.
- FR-MRO-05 Endpoint baca cascading: daftar tahun tersedia; Program; Kegiatan per Program; KRO per Kegiatan; RO per KRO. Untuk Satker, seluruh daftar otomatis difilter berdasarkan Unit Eselon II akun. **[K-05]** Filter dilakukan pada level baris, karena **[Fakta]** 11 dari 49 Kegiatan pada dataset 2026 dipakai oleh lebih dari satu Unit Eselon II.
- FR-MRO-06 Impor dataset dilakukan oleh ROCAN; dataset baru tidak menimpa dataset tahun lain dan pengajuan lama tetap mereferensikan baris yang dipakai saat diajukan (snapshot kode dan label).

### 8.4 Pengajuan (Review_Request)
- FR-REQ-01 Field pengajuan sesuai §7.3.
- FR-REQ-02 Pengajuan menyimpan snapshot kode dan label hierarki, unit, dan referensi baris Master RO.
- FR-REQ-03 Satker hanya dapat melihat pengajuan miliknya; ROCAN melihat seluruhnya. Filter daftar: status, tahun anggaran, program, kegiatan, KRO, RO, kategori usulan, rentang tanggal.
- FR-REQ-04 Pengajuan yang berhasil **memicu review secara otomatis** (enqueue `review_task`); tidak ada pemicuan manual. **[K-25]**
- FR-REQ-05 Resubmisi sesuai §7.6.

### 8.5 Pipeline review
- FR-PIPE-01 Review **berjalan otomatis** saat Satker submit/resubmit (tanpa pemicuan manual). ROCAN hanya dapat **memicu ulang** pengajuan berstatus `gagal` (`retry-review`). Keputusan akhir tetap pada ROCAN; hasil AI yang belum diverifikasi dapat dibaca Satker dengan penanda (K-32). **[K-25]**
- FR-PIPE-02 Pemicuan bersifat idempoten: submit pada pengajuan yang sedang `dalam_proses` tidak membuat Run_Review/job ganda.
- FR-PIPE-03 Pipeline dijalankan oleh Celery worker; tiap tahap pada §7.4 mencatat status (`menunggu`, `berjalan`, `selesai`, `gagal`, `dilewati`), waktu mulai/selesai, dan error yang aman. **[Usulan]** untuk nilai status tahap.
- FR-PIPE-04 Kegagalan satu item pemeriksaan tidak menggagalkan seluruh review; item tersebut diberi status `Terjadi Kesalahan pada proses` beserta alasannya. Status pengajuan `gagal` hanya dipakai bila Hasil_AI tidak dapat disusun sama sekali (misalnya ekstraksi kedua dokumen gagal pada jalur utama dan fallback). **[Usulan]**
- FR-PIPE-05 Progres tidak menampilkan persentase atau perkiraan waktu selesai tanpa dasar pengukuran; yang ditampilkan adalah tahap aktif, tahap selesai, dan durasi berjalan.

### 8.6 Integrasi modul ekstraksi TOR/RAB Tim 1 (in-repo) dan fallback Docling
- FR-EXT-01 Aplikasi memperoleh ekstraksi dengan memanggil fungsi modul in-repo milik Tim 1 (`app.services.ingestion_tor_rab`): `extract(tor_path, rab_path)`. Bukan melalui HTTP. **[K-26]** `index()` tidak dipanggil. **[K-27]**
- FR-EXT-02 Jalur utama berjalan di dalam proses worker: `extract()` mengembalikan JSON ekstraksi + hasil Lapis A. Signature final dan dependensi Python modul Tim 1 disepakati bersama Tim 1. **[OQ-03]**
- FR-EXT-03 (**digantikan K-34:** kontrak v2.0 di `docs/api/team-a-extraction.md`) Kontrak keluaran ekstraksi mengikuti `docs/api/schemas/team1-extraction.schema.json` (salinan `Kontrak_Data_Tim1_Tim2/skema_ekstraksi.schema.json` draft v1.0): wajib `schema_version`, `dokumen`, `halaman[]`, `blok[]`, `peringatan[]`; opsional `tabel[]`, `gambar[]`, `tanda_tangan[]`. **[K-19]** Aplikasi memvalidasi JSON terhadap schema dan menolak keluaran yang tidak valid.
- FR-EXT-04 Aturan kontrak yang wajib dihormati aplikasi **[Fakta]** (README Kontrak Data §4): `peringatan` wajib ada walau kosong; `halaman` adalah nomor halaman fisik PDF; `jumlah_kolom_konsisten=false` pada tabel menandakan ekstraksi bermasalah; jenis dokumen `TIDAK_DIKENALI` menghentikan pemrosesan dokumen tersebut.
- FR-EXT-05 Lapis A: hasil pemeriksaan format dari `extract().format_check` dipetakan ke item checklist format. **[K-15]** Format hasil Lapis A belum disepakati. **[OQ-04]**
- FR-EXT-06 Pemilihan jalur ekstraksi utama vs fallback Docling menjadi **tanggung jawab internal modul Tim 1**; backend hanya menerima hasil akhir `extract()`. **[K-26]** Kriteria fallback adalah urusan modul. **[OQ-05]**
- FR-EXT-07 Pada jalur fallback internal, modul Tim 1 memetakan keluaran Docling ke struktur Kontrak Data agar tahap hilir tidak berubah. Bagian yang tidak dapat dihasilkan Docling secara setara (misalnya `tanda_tangan[]`) dicatat dalam `peringatan[]`, bukan dikarang. **[Usulan]**
- FR-EXT-08 Bila `extract().format_check` tidak tersedia (jalur fallback), item format `team1_lapis_a` terkait diberi status `Terjadi Kesalahan pada proses` dengan alasan "Hasil Lapis A tidak tersedia (jalur fallback)", sehingga ROCAN dapat memeriksa manual atau memicu ulang.
- FR-EXT-09 Hasil Review_Request mencatat jalur ekstraksi yang dilaporkan modul (utama atau fallback) beserta versi sistem ekstraksi.
- FR-EXT-10 TOR/RAB tidak di-embed sebagai *passage* dan tidak dicari dengan vector search. Hasil ekstraksi Tim 1 sudah terbagi per bagian (`blok[]` dengan `judul_bab`/`judul_sub_bab`); tahap review memakai bagian yang sesuai item checklist, dan bagian yang terlalu panjang dipotong tanpa embedding. Retrieval dokumen acuan memakai potongan bagian TOR sebagai *query* ke `doc_acuan`, sama dengan setup eval retrieval (FR-DOC-08). **[K-27]**

### 8.7 Checklist
- FR-CHK-01 ROCAN memasukkan dan mengelola item checklist secara manual; tidak ada impor XLSX pada MVP.
- FR-CHK-02 Setiap item menyimpan ID internal stabil, kode tampilan klien (misalnya `I.M.1`, `II.B.2`), bagian, jenis pemeriksaan (format/kelengkapan, substansi, tabel acuan, kategorisasi), teks kriteria, relasi parent/sub-item, metode pemeriksaan, sumber pelaksana (Tim 1 Lapis A atau aplikasi), serta field bukti/feedback yang disyaratkan item tersebut.
- FR-CHK-03 Checklist berversi; hanya satu versi aktif; review lama tetap terhubung ke versi yang dipakai.
- FR-CHK-04 Status hasil per item hanya salah satu dari: `Sesuai`, `Tidak Sesuai atau perlu revisi`, `Terjadi Kesalahan pada proses`.
- FR-CHK-05 Status `Tidak Sesuai atau perlu revisi` dipakai bila dokumen tidak memenuhi kriteria; `Terjadi Kesalahan pada proses` dipakai bila pemeriksaan gagal secara teknis atau bahan pemeriksaan tidak tersedia.

### 8.8 Pemeriksaan substansi berbasis RAG
- FR-RAG-01 Untuk setiap item substansi, sistem menemukan bagian TOR/RAB yang relevan terlebih dahulu, lalu (bila item mensyaratkan rujukan) mengambil potongan dokumen acuan dari Qdrant dengan potongan bagian itu sebagai query dan filter status aktif, jenis, dan tahun.
- FR-RAG-02 LLM menilai berdasarkan rubrik item dan hanya boleh merujuk potongan yang diberikan. Kutipan bukti (dokumen, halaman, kutipan verbatim) wajib bila disyaratkan item.
- FR-RAG-03 Validator output memeriksa schema, nilai status yang diizinkan, dan bahwa setiap kutipan benar-benar ada pada sumber yang dirujuk. Hasil yang gagal validasi diberi status `Terjadi Kesalahan pada proses`.
- FR-RAG-04 Penyebutan nama regulasi di checklist tidak dianggap sebagai bukti; bukti harus berasal dari dokumen acuan aktif.
- FR-RAG-05 Dokumen TOR/RAB yang sedang direview tidak dimasukkan ke koleksi Qdrant dokumen acuan.

### 8.9 Screening 2 — verifikasi klaim kategori
- FR-S2-01 Kategori usulan K1–K4 yang dipilih Satker adalah klaim; Screening 2 memverifikasi klaim tersebut. **[K-04]**
- FR-S2-02 Kriteria mengikuti sheet `Screening 2 baru` pada workbook checklist: 1.0 → Kategori 1, 2.0 → Kategori 2, 3.0 → Kategori 3, 4.0 → Kategori 4 (fallback bila RO tidak memenuhi kategori 1–3). **[Fakta]** Sheet `Screening 2` (versi lama, 12 kriteria) tidak dipakai. **[K-20]**
- FR-S2-03 Keluaran: kategori rekomendasi sistem, status kesesuaian klaim (`Sesuai` bila rekomendasi sama dengan klaim; `Tidak Sesuai atau perlu revisi` bila berbeda; `Terjadi Kesalahan pada proses` bila gagal dinilai), alasan, dan bukti dari TOR serta dokumen acuan. **[Usulan]** untuk pemetaan status.
- FR-S2-04 Data Prioritas Nasional dari Master RO ditampilkan kepada ROCAN sebagai konteks, tetapi tidak otomatis menentukan kategori. **[Usulan]**
- FR-S2-05 ROCAN menetapkan kategori final.

### 8.10 Tabel acuan terstruktur (BAS, SBM, KRO)
- FR-TBL-01 Item checklist yang menyangkut kode akun BAS, batas harga satuan SBM, KRO/RO, dan rasio biaya pendukung diperiksa secara deterministik (lookup dan perhitungan oleh kode program), bukan oleh LLM. Lookup BAS/SBM dikerjakan modul Tim 1. **[K-07], [K-28]**
- FR-TBL-02 JSON BAS/SBM memuat tahun anggaran, dokumen sumber, dan halaman per baris; checksum file yang dipakai tercatat per Run_Review.
- FR-TBL-03 Sumber MVP **[Fakta]** (folder `dokumen-pendukung/2. Dokumen pendukung (kepmen, dll)/04. Tabel SBM dan Bagan Akun standar (diekstrak)/`): `KODE AKUN STANDAR KEP DIRJEN PERBENDAHARAAN 331.pdf`, `SBM 2026 - PMK 032 2025.pdf`, `SBM 2027 dan PMK_/2026pmkeuangan054 TTD.pdf`, `SBM 2027 dan PMK_/KMK-296-Tahun-2026-tentang-Rincian-Besaran-Biaya-Masukan-TA-2027.pdf`. Referensi KRO/RO memakai Master RO.
- FR-TBL-04 Hasil awal ekstraksi diverifikasi sekali oleh Tim 1 sebelum dipakai; setiap perubahan file berarti verifikasi ulang. **[K-08]** Karena ekstraksi memakai LLM, verifikasi sebaiknya menyertakan cek otomatis: setiap besaran di JSON muncul di teks halaman sumbernya, dan jumlah baris per bagian sama dengan PDF. **[Usulan]**
- FR-TBL-05 Angka dari RAB yang diperoleh melalui ekstraksi tabel dengan kualitas rendah (misalnya `jumlah_kolom_konsisten=false`) tidak dipakai untuk keputusan otomatis; item terkait diberi status `Terjadi Kesalahan pada proses` dengan alasan.
- FR-TBL-06 Definisi komponen biaya pendukung dan denominator rasio 30% mengikuti checklist; bila belum rinci, dicatat sebagai blocker item tersebut. **[OQ-10]**
- FR-TBL-07 Setiap hasil perhitungan menampilkan komponen yang dihitung, rumus, nilai, dan sumber angka agar dapat diaudit ROCAN.

### 8.11 Dokumen acuan dan ingestion
- FR-DOC-01 ROCAN mengunggah, melihat, menonaktifkan, dan memicu ulang ingestion dokumen acuan.
- FR-DOC-02 Korpus MVP: seluruh file PDF/XLSX dalam `dokumen-pendukung/2. Dokumen pendukung (kepmen, dll)/` **[K-21]**, kecuali baris tabel SBM/BAS: dokumen berkategori `sbm_bas` hanya menyumbang teks peraturannya (pasal, definisi di lampiran), dan XLSX berkategori itu ditolak. **[K-28]**
- FR-DOC-03 PDF/DOCX dikonversi Doclingo (layout, OCR, struktur tabel) menjadi JSON `DoclingDocument`; PDF di atas 100 halaman dikirim per 100 halaman dan digabung dengan nomor halaman asli. Chunking dikerjakan aplikasi. Teks naratif di-chunk `HybridChunker` (maks 400 token, tokenizer model embedding). Tabel di-chunk **per baris data**: baris seksi di atasnya (nomor bertingkat 11 > 11.1, atau Program > Kegiatan > Sasaran > indikator) menjadi jalur di depan teks; tabel tanpa header yang bersambung di halaman berikutnya digabung ke tabel sebelumnya; tabel yang mengulang header di halaman berikutnya (tepat sesudah tabel sebelumnya) meneruskan jalur seksinya walau kolomnya dipecah berbeda; baris judul yang melintang semua kolom masuk jalur, baris nomor kolom "(1) (2) (3)" dibuang, dan kolom yang berada di bawah satu label header dihitung sebagai satu kolom; chunk daftar isi dibuang. Batas embedding 1024 token per chunk; hanya baris yang lebih panjang dari itu yang dipecah jadi jendela bertumpuk 50 token. Setiap chunk menyimpan jalur heading di teksnya, dan yang di-embed adalah `judul dokumen, tahun <effective_year>` + teks chunk. **[Fakta]** Feedback tim teknis Komdigi (Nov 2026): chunk tabel lama terpotong di tengah baris dan SBM 2026/2027 tertukar karena tahun tidak ikut di-embed.
- FR-DOC-04 Ingestion gagal bila jumlah chunk nol; tidak ada indexing parsial diam-diam.
- FR-DOC-05 Setiap chunk menyimpan provenance: dokumen, versi, halaman, section, jenis dokumen, tahun berlaku, status dokumen.
- FR-DOC-06 Ingestion idempoten berdasarkan checksum dokumen; unggah ulang dokumen yang sama tidak membuat chunk ganda.
- FR-DOC-07 File XLSX (misalnya matriks Renstra) dibaca langsung dari workbook (openpyxl, nilai hasil formula, hanya sheet yang terlihat), satu chunk per baris data dengan jalur seksi seperti FR-DOC-03. **[Fakta]** Docling memecah sheet Renstra di kolom kosong sehingga nama indikator terpisah dari targetnya, dan ikut memasukkan sheet tersembunyi.
- FR-DOC-07a Retrieval dokumen acuan dapat difilter `fiscal_year`: chunk SBM/BAS hanya yang `effective_year`-nya sama atau kosong; kategori lain tidak difilter. Aturan tahun SBM mana yang berlaku untuk TOR menunggu konfirmasi ROCAN.
- FR-DOC-08 Model embedding: `Qwen/Qwen3-Embedding-0.6B` (1024 dim, fp32), collection Qdrant `doc_acuan_qwen3`. Passage tanpa prefix; query memakai prompt `query` bawaan model (`Instruct: Given a web search query, retrieve relevant passages that answer the query\nQuery:`), sama dengan saat eval. Ganti model = collection baru + re-ingest.

### 8.12 Verifikasi ROCAN
- FR-VER-01 Hasil_AI immutable; seluruh perubahan ROCAN tersimpan sebagai Hasil_Final dengan riwayat perubahan (siapa, kapan, nilai lama/baru, alasan).
- FR-VER-02 Tampilan memisahkan hasil per bagian (Lapis A/format, substansi, tabel acuan, Screening 2), dengan bukti dan halaman.
- FR-VER-03 Sejak status `siap_diverifikasi`, Satker pemilik dapat membaca Hasil_AI apa adanya, berpenanda "belum diverifikasi ROCAN", tanpa kategori final, keputusan, `provenance`, dan alasan kesalahan teknis. Suntingan ROCAN yang belum difinalisasi tidak ditampilkan. Setelah finalisasi, Satker melihat Hasil_Final dan keputusan. Resubmisi tetap hanya dari `selesai_revisi`. **[K-32]**

### 8.13 Notifikasi
- FR-NTF-01 Notifikasi in-app saat status pengajuan berubah, kepada pengguna yang relevan.
- FR-NTF-02 Email kepada Satker saat hasil final dikirim. **[K-10]** Provider SMTP ditetapkan. **[OQ-09]**
- FR-NTF-03 Notifikasi kepada ROCAN saat ingestion dokumen acuan selesai/gagal dan saat review siap diverifikasi atau gagal.
- FR-NTF-04 Penanda notifikasi: jumlah belum dibaca dan aksi tandai dibaca.

### 8.14 Progres
- FR-PRG-01 Frontend memperoleh progres melalui polling berkala ke endpoint progres. **[K-18]** Interval default diusulkan 5 detik saat halaman detail terbuka dan berhenti saat status akhir tercapai. **[Usulan]**
- FR-PRG-02 Satker hanya dapat memperoleh progres pengajuan miliknya; ROCAN seluruhnya.
- FR-PRG-03 Worker yang melakukan polling ke Docling memberi jeda 2–5 detik antar-pemeriksaan. **[Fakta]** Panduan Docling §5.

### 8.15 Dashboard dan halaman
- FR-UI-01 Dashboard per peran: Satker (pengajuan miliknya dan statusnya), ROCAN (antrean `menunggu_review`, `dalam_proses`, `siap_diverifikasi`, `gagal`), Super Admin (akun).
- FR-UI-02 Halaman: login, daftar/detail pengajuan, form pengajuan, progres, editor verifikasi, checklist, dokumen acuan, Master RO, manajemen akun, notifikasi, kurasi data.
- FR-UI-03 Seluruh label dan pesan antarmuka dalam Bahasa Indonesia.

## 9. Kebutuhan Non-Fungsional

| Area | Kebutuhan |
|---|---|
| Keamanan | JWT, RBAC, hashing kata sandi, validasi upload, isolasi data antar-Satker, storage privat. |
| Integritas | Transisi status dan notifikasi dalam transaksi; satu checklist aktif; Hasil_AI immutable; snapshot Master RO pada pengajuan. |
| Keandalan | Pekerjaan panjang melalui Celery; retry terbatas dengan backoff; idempotensi pemicuan dan ingestion. |
| Kinerja | Doclingo memproses satu job pada satu waktu di GPU yang dipakai bersama (antrean maksimal 8 job; penuh → 503 `busy`), batas 50 MB dan 500 halaman per berkas. **[Fakta]** Dokumentasi Doclingo v0.2.0 §2.2, §2.5. Dokumen 400+ halaman gagal sebagai satu job, sehingga PDF dikirim per 100 halaman. Embedding Qwen3 berjalan di CPU worker. Target kinerja aplikasi ditetapkan setelah pengukuran sendiri. **[OQ-13]** |
| Observability | Durasi dan hasil setiap tahap pipeline dan panggilan eksternal (Tim 1, Docling, LLM) tercatat tanpa memuat data sensitif. |
| Auditabilitas | Versi dokumen, pengajuan, checklist, tabel acuan, dataset Master RO, prompt, dan model tercatat pada setiap hasil. |
| Maintainability | Provider LLM, embedding, ekstraksi, dan storage melalui antarmuka yang dapat diganti lewat konfigurasi. |
| Bahasa | Antarmuka Bahasa Indonesia. |
| API | Seluruh endpoint publik memakai prefix `/api/v1`, termasuk dokumentasi dan health. |
| Data residency | Pengiriman dokumen ke layanan eksternal (Tim 1, Docling kampus, provider LLM) memerlukan persetujuan kebijakan data. **[OQ-01]** |

## 10. Arsitektur dan Batas Integrasi

### 10.1 Komponen

| Komponen | Peran |
|---|---|
| Frontend React/TypeScript | Antarmuka seluruh peran; memanggil REST API. |
| Backend FastAPI (modular monolith) | Auth, RBAC, pengajuan, Master RO, checklist, orkestrasi review, verifikasi, notifikasi. |
| Celery worker + Redis | Pipeline review, ingestion dokumen acuan, email. Antrean dipisah per jenis pekerjaan. **[Usulan]** |
| PostgreSQL | Data transaksional, hasil review (JSON), versi, audit. |
| Qdrant | Embedding dan payload chunk dokumen acuan. |
| File storage | PDF pengajuan dan dokumen acuan; lokal atau S3-compatible melalui abstraksi. |
| LLM provider | Penilaian substansi dan Screening 2; provider belum ditetapkan. **[OQ-01]** |

### 10.2 Integrasi eksternal

| Sistem | Pemilik | Arah | Kontrak |
|---|---|---|---|
| Ekstraksi + Lapis A | Tim 1 (modul in-repo) | Worker memanggil `extract(tor,rab)` (in-process, bukan HTTP); `index()` tidak dipanggil **[K-27]** | `docs/api/schemas/team1-extraction.schema.json` draft v1.0 **[K-19]**; interface modul di `docs/api/contract.md` §4 **[K-26]**; signature & dependensi **[OQ-03]**; format Lapis A `docs/api/schemas/team1-format-check.schema.json` (usulan) **[OQ-04]** |
| Doclingo (Docling kampus) | BTD UGM | Aplikasi → Doclingo | Base URL `https://dts-lab.web.id/doclingo` (`DOCLING_BASE_URL`); kunci agen Bearer dari admin Doclingo (`DOCLING_API_KEY`), karena login Google aktif dan permintaan tanpa kunci dijawab 401. **[Fakta]** Dokumentasi Doclingo v0.2.0 §3. Dipakai untuk ingestion dokumen acuan; fallback ekstraksi TOR/RAB adalah urusan modul Tim 1. **[K-29]** |
| SMTP | Belum ditetapkan | Aplikasi → Satker | **[OQ-09]** |

### 10.3 Endpoint Doclingo yang dipakai **[Fakta]** (Dokumentasi Doclingo v0.2.0 §3)

| Keperluan | Endpoint |
|---|---|
| Buat job konversi | `POST /api/convert?format=json&extract_images=false` (isi berkas mentah, header `X-Filename`) → `{"jobId"}` |
| Status job | `GET /api/jobs/{id}` (`queued → running → done/error`, progres `completedPages/totalPages`) |
| Unduh hasil | `GET /api/jobs/{id}/download` → JSON `DoclingDocument` |
| Kesehatan | `GET /healthz` (tanpa autentikasi) |

Autentikasi, batas, dan pemotongan PDF per 100 halaman dirinci di `docs/api/contract.md` §5. **[K-29]**

## 11. Entitas Data Utama

| Entitas | Atribut inti |
|---|---|
| User | NIP unik, nama, email, hash kata sandi, peran, status aktif, unit_eselon1, unit_eselon2 (wajib untuk Satker). |
| MasterRODataset | Tahun anggaran, file sumber, checksum, waktu impor, pengimpor, status aktif, laporan validasi. |
| MasterRORow | Dataset, kode+label program/kegiatan/KRO/RO, unit_eselon1, unit_eselon2, prioritas, nilai mentah. |
| ReviewRequest | Pemilik, judul, deskripsi, tahun, snapshot hierarki/unit/prioritas, referensi MasterRORow, kategori klaim K1–K4, path TOR/RAB, status, versi, parent, jumlah resubmisi, jalur ekstraksi. |
| ExtractionResult | Request, dokumen (TOR/RAB), sumber (Tim 1/fallback Docling), versi schema, JSON ekstraksi, peringatan. |
| PipelineStage | Request, tahap, status, mulai, selesai, error aman. |
| ChecklistVersion / ChecklistItem | Versi, aktif; item dengan ID stabil, kode klien, bagian, jenis, kriteria, parent, metode, pelaksana, field bukti. |
| ReviewResult | Request, versi checklist, Hasil_AI (immutable), Hasil_Final, riwayat edit, kategori rekomendasi dan final Screening 2. |
| ReferenceDocument | Metadata, checksum, status ingestion, status berlaku, jumlah chunk, error. |
| ReferenceTable / ReferenceTableRow | Tidak dipakai sejak K-28 (tabel BAS/SBM berupa JSON statis); tabel database masih ada, belum dihapus. |
| Notification | Penerima, jenis, pesan, request terkait, status baca. |

## 12. Prinsip API

- Seluruh endpoint publik berada di bawah `/api/v1`.
- Rincian endpoint, payload, dan kode error dikelola di `docs/api/contract.md`, termasuk interface modul in-repo Tim 1 (§4) dan Docling (§5).
- Kelompok endpoint: `auth`, `users`, `master-data` (Master RO cascading), `review-requests` (termasuk `retry-review` untuk ROCAN pada status `gagal`, `progress`, `resubmit`, `result`, `finalize`), `checklists`, `reference-documents`, `reference-tables`, `notifications`, `curation`, `health`. Review dipicu otomatis saat submit (tanpa `start-review`).
- **[Fakta]** Runtime backend saat ini masih memakai prefix `/api/...` dan skema pengajuan lama (`nama_program`, `master_ro_id`); migrasi ke PRD v2 adalah pekerjaan implementasi.

## 13. Status dan State Machine

### 13.1 Status pengajuan

```
menunggu_review --(ROCAN mulai review)--> dalam_proses
dalam_proses --> siap_diverifikasi | gagal
gagal --(ROCAN mulai ulang)--> dalam_proses            [Usulan]
siap_diverifikasi --(ROCAN finalisasi)--> selesai_revisi | selesai_disetujui
selesai_revisi --(Satker resubmisi)--> menunggu_review (versi baru)
```

### 13.2 Status hasil per item
`Sesuai` · `Tidak Sesuai atau perlu revisi` · `Terjadi Kesalahan pada proses`. Tidak ada status lain.

### 13.3 Kategori
- Klaim Satker: K1 RO Wajib, K2 RO Prioritas Strategis, K3 RO Strategis/Diskresioner, K4 RO Non-Strategis.
- Rekomendasi Screening 2 dan kategori final ROCAN memakai himpunan yang sama.

## 14. Inventaris Data Sumber

| Data | Lokasi | Fakta | Penggunaan |
|---|---|---|---|
| Master RO 2026 | `dokumen-pendukung/Daftar RO, KRO, Program/laporan_renja_2026(Laporan RENJA KL).csv` (+ `.xlsx`) | 431 baris; 4 Program; 9 Unit Eselon I; 61 pasangan Eselon I/II; 133 baris Prioritas Nasional, 298 Bukan Prioritas Nasional | Dropdown, unit akun |
| Master RO 2027 | `.../laporan_renja_2027.xlsx` | 503 baris berisi; kolom sama; belum divalidasi | Dropdown TA 2027 |
| Checklist | `dokumen-pendukung/Checklist Reviu Analisis (1) (2).xlsx` | Sheet `Screening satu`, `Screening 2 baru` (4 kriteria), `Screening 2` (12 kriteria, tidak dipakai) | Input manual checklist |
| Dokumen acuan | `dokumen-pendukung/2. Dokumen pendukung (kepmen, dll)/` | 9 subfolder: RPJMN, Renstra, RKP, SBM & BAS, draft Kepmen, PMK 41, Perpres/direktif, PKPN, PN/SBPI | Korpus RAG (seluruhnya **[K-21]**) dan sumber tabel acuan |
| Pasangan TOR/RAB | `dokumen-pendukung/8. Pasangan TOR dan RAB/` | 7 subfolder; 6 pasangan lengkap | Golden set, uji integrasi |
| Contoh ekstraksi Tim 1 | `C:/Users/akmal/Kontrak_Data_Tim1_Tim2/contoh_output_tim1.json` | Tervalidasi terhadap schema menurut README kontrak | Data uji sebelum service Tim 1 siap |
| Panduan Docling | `dokumen-pendukung/PANDUAN-PENGGUNA-DOCLING.pdf` | Disusun 19 Oktober 2026; layanan `/docling` digantikan Doclingo (K-29) | Integrasi Docling (lama) |
| Dokumentasi Doclingo | Dokumentasi teknis v0.2.0 (kode per 7 November 2026), BTD UGM | Diterima 19 November 2026 | API, autentikasi, batas layanan |

## 15. Metrik Keberhasilan

Target kuantitatif belum ditetapkan stakeholder. **[OQ-14]** Metrik yang wajib diukur pada golden set:
- cakupan: seluruh item checklist aktif memiliki hasil;
- kesepakatan dengan label ahli per jenis pemeriksaan (precision/recall atau agreement);
- ketepatan kutipan: proporsi kutipan yang benar-benar ada pada halaman sumber yang dirujuk;
- ketepatan Screening 2 terhadap label kategori;
- latensi per tahap pipeline dan total dari pemicuan sampai `siap_diverifikasi`;
- tingkat kegagalan dan pemakaian jalur fallback;
- proporsi item yang diubah ROCAN (indikator kebutuhan perbaikan).

## 16. Risiko dan Mitigasi

| Risiko | Mitigasi |
|---|---|
| Halusinasi LLM | Human review wajib, kutipan wajib, validator kutipan, golden set. |
| Doclingo lambat, penuh, atau dimulai ulang | PDF dikirim per 100 halaman, polling berjeda 3 detik, batas 30 menit per bagian, dan task ingestion diulang 3 kali (jeda 60 detik) bila gagal; restart Doclingo menggagalkan job yang sedang berjalan. Ingestion dokumen acuan dijalankan di luar jam review bila perlu. |
| Modul Tim 1 belum siap atau berubah format | Antarmuka `extract`/`index` + validasi JSON Schema; pengembangan memakai modul tiruan dan `contoh_output_tim1.json`; perubahan format wajib menaikkan `schema_version`. |
| Fallback menghilangkan hasil Lapis A | Item format ditandai `Terjadi Kesalahan pada proses` dengan alasan jelas; ROCAN dapat memeriksa manual atau memicu ulang (`retry-review`). |
| Korpus mengandung duplikasi dan dokumen yang diberi label "TIDAK PERLU DIEKSTRAK" | **[Fakta]** Nama folder RPJMN, RKP, PMK 41 versi penuh, dan sebagian Perpres/PKPN memuat label tersebut, dan PMK 41 tersedia dalam versi summary dan penuh. Korpus tetap diingest seluruhnya sesuai K-21; mitigasi: metadata jenis/versi pada chunk, filter retrieval, dan evaluasi retrieval terhadap golden set. Waktu ingestion awal menjadi lebih panjang. |
| Data Master RO tidak bersih | Laporan validasi impor; baris bermasalah tidak dipakai dropdown sampai diperbaiki. |
| Tabel BAS/SBM salah ekstrak (diekstrak Tim 1 dengan LLM) | Verifikasi hasil awal oleh Tim 1, provenance halaman per baris, dan cek otomatis besaran terhadap teks halaman sumber (FR-TBL-04). |
| Kebocoran dokumen ke layanan eksternal | Keputusan kebijakan data sebelum produksi **[OQ-01]**; Doclingo memakai kunci agen; kunci disimpan di `.env` server, tidak di repo. Riwayat job kunci agen disimpan Doclingo 7 hari. |
| Golden set kecil (6 pasangan lengkap) | Hasil evaluasi dilaporkan sebagai indikasi awal, bukan klaim akurasi umum. |
| Perbedaan PRD v2 dengan `.kiro` | `.kiro` diselaraskan 27 Okt 2026 (K-24); perubahan berikutnya dicatat di §19 lalu diselaraskan. |

## 17. Pertanyaan Terbuka

| ID | Pertanyaan | Dampak bila belum dijawab |
|---|---|---|
| OQ-01 | Provider LLM dan kebijakan pengiriman dokumen ke layanan eksternal (LLM cloud, Docling kampus). | Tahap T6–T7 dan deployment produksi tertahan. |
| ~~OQ-02~~ | ~~Model embedding dan parameter indeks Qdrant.~~ **DIPUTUSKAN (Nov 2026, menggantikan e5-base)**: `Qwen/Qwen3-Embedding-0.6B` (1024 dim) tanpa reranker; eval chunk TOR -> dokumen acuan: nDCG@5 0,531 (e5-base 0,301), reranker tidak menambah signifikan; tim teknis Komdigi mereproduksi keunggulan qwen3. `QDRANT_VECTOR_SIZE=1024`, collection `doc_acuan_qwen3`. Konsekuensi: embed korpus penuh di GPU (Kaggle); embed di CPU ~8x lebih lambat dari e5. | Selesai. |
| OQ-03 | Interface final modul in-repo Tim 1 (`extract`/`index`): signature, dependensi Python, perilaku error. | Implementasi `ingestion_tor_rab` nyata hanya dapat diuji dengan tiruan. |
| OQ-04 | Format hasil Lapis A (usulan Kontrak Data: `{item_id, status, bukti}`) dan pemetaan 38 item Lapis A ke kode checklist. | Item format tidak dapat digabung ke Hasil_AI. |
| OQ-05 | Kriteria fallback internal modul Tim 1 (urusan Tim 1). | Perilaku fallback tidak dapat diuji end-to-end. |
| ~~OQ-06~~ | ~~Konfirmasi perlakuan item Lapis A pada jalur fallback.~~ **DIPUTUSKAN**: item Lapis A pada jalur fallback diberi status `Terjadi Kesalahan pada proses` dengan alasan "Hasil Lapis A tidak tersedia (jalur fallback)" sehingga ROCAN dapat memeriksa manual atau memicu ulang (FR-EXT-08). | Selesai. |
| ~~OQ-07~~ | ~~Penyimpanan token di browser.~~ **DIPUTUSKAN**: localStorage (MVP); token access 30 menit, refresh 7 hari. Upgrade ke httpOnly cookie dipertimbangkan di Fase 2. | Selesai. |
| ~~OQ-08~~ | ~~Batas jumlah resubmisi, ukuran maksimum file, dan retensi file.~~ **DIPUTUSKAN**: file maks **20 MB** (`MAX_FILE_SIZE_MB=20`). Batas resubmisi semula 3 kali dicabut atas permintaan ROCAN (K-35). | Selesai. |
| OQ-09 | Provider SMTP dan lingkungan uji email. | Email final tidak dapat diuji end-to-end. |
| OQ-10 | Definisi komponen biaya pendukung dan denominator rasio 30%. | Item rasio biaya pendukung diberi `Terjadi Kesalahan pada proses`. |
| OQ-12 | Dukungan Docling untuk XLSX (matriks Renstra). | Dokumen XLSX mungkin memerlukan jalur konversi lain. |
| OQ-13 | Target kinerja (SLA), volume dokumen, jumlah pengguna bersamaan. | Kapasitas worker belum dapat dirancang. |
| OQ-14 | Target metrik mutu yang disepakati stakeholder. | Tidak ada kriteria kelulusan kuantitatif. |
| OQ-15 | Target deployment (on-premise/cloud) dan lingkungan produksi. | Deployment produksi tertahan. |
| OQ-16 | ~~Apakah pemicuan ulang dari status `gagal` disetujui~~ → **Diputuskan**: ROCAN dapat `retry-review` dari `gagal` (K-25). | Selesai. |
| OQ-17 | ~~Apakah `index()` modul Tim 1 dan collection Qdrant `tor_rab` masih diperlukan?~~ → **Diputuskan Tim 2**: tidak diperlukan (K-27); backend tidak memanggil `index()`. Sisa: Tim 1 menghapus `index()` dari modul. | Stub `index()` masih ada di modul Tim 1 sampai dihapus. |

## 18. Kriteria Penerimaan MVP (Definition of Done)

1. Satker dapat login, mengisi form dengan dropdown cascading yang terfilter unitnya, mengunggah TOR/RAB, dan melihat status pengajuannya saja.
2. Pengajuan memicu review secara otomatis; ROCAN hanya memicu ulang pengajuan berstatus `gagal`.
3. Pipeline berjalan dari submit otomatis sampai `siap_diverifikasi` pada minimal satu pasangan golden set melalui jalur utama modul Tim 1 (atau implementasi tiruan bila modul belum tersedia, dengan catatan eksplisit) dan melalui jalur fallback Docling internal modul.
4. Setiap item checklist aktif memiliki salah satu dari tiga status, dengan bukti sesuai persyaratan item.
5. Item BAS/SBM/KRO dinilai melalui tabel acuan terverifikasi, bukan LLM.
6. Retrieval mengambil potongan dari dokumen acuan aktif dengan provenance halaman.
7. ROCAN dapat mengedit Hasil_Final tanpa mengubah Hasil_AI, memfinalisasi, dan Satker menerima notifikasi in-app dan email.
8. Resubmisi menghasilkan versi baru dan mempertahankan riwayat.
9. Uji keamanan: akses lintas Satker, lintas peran, dan upload tidak valid ditolak.
10. Seluruh endpoint publik berada di `/api/v1`; unit, integration, dan E2E test yang relevan lulus.

## 19. Log Keputusan

| ID | Keputusan | Tanggal |
|---|---|---|
| K-01 | PRD v2 menjadi landasan utama; `.kiro` diselaraskan kemudian dengan izin. | 27 Okt 2026 |
| K-02 | RAG dokumen acuan masuk MVP: unggah ROCAN → Docling kampus → Qdrant. | 27 Okt 2026 |
| K-03 | Docling adalah layanan kampus; aplikasi tidak men-deploy Docling. | 26 Okt 2026 |
| K-04 | K1–K4 pilihan Satker adalah klaim; Screening 2 memverifikasinya. | 27 Okt 2026 |
| K-04b | Prioritas diambil dari baris Master RO yang dipilih, read-only. | 27 Okt 2026 |
| K-05 | Unit Eselon I/II berasal dari profil akun Satker; dropdown difilter sesuai unit. | 27 Okt 2026 |
| K-06 | Super Admin memilih Unit Eselon I/II dari daftar RENJA saat membuat akun. | 27 Okt 2026 |
| K-07 | Tabel terstruktur BAS/SBM/KRO + lookup rule masuk MVP. | 27 Okt 2026 |
| K-08 | Tabel BAS/SBM dibuat sekali oleh Tim 1 (ekstraksi + verifikasi hasil awal), bukan diimpor ROCAN. Rencana awal (ekstraksi Docling → verifikasi → impor ROCAN, 27 Okt 2026) digantikan K-28. | 19 Nov 2026 |
| K-09 | Tahun Anggaran berupa dropdown, hanya tahun yang memiliki dataset. | 27 Okt 2026 |
| K-10 | MVP mencakup email final, resubmisi, golden set, dan pipeline data SFT; training SFT di Fase 2. | 27 Okt 2026 |
| K-11 | Label golden set disusun Tim 2, diverifikasi ROCAN/klien. | 27 Okt 2026 |
| K-12 | Form memuat Judul/Nama usulan dan Deskripsi, keduanya wajib. | 27 Okt 2026 |
| K-13 | ~~Ekstraksi TOR/RAB via service API Tim 1 (polling/callback)~~ → **digantikan K-26** (modul in-repo). | 27 Okt 2026 (super. 1 Nov 2026) |
| K-14 | Master RO = master pilihan dropdown pengajuan Satker. | 27 Okt 2026 |
| K-15 | Lapis A dijalankan Tim 1; hasilnya dari `extract().format_check` (modul in-repo). | 27 Okt 2026 |
| K-16 | ~~Pengajuan tidak memicu review; ROCAN memicu review~~ → **digantikan K-25** (otomatis saat submit). | Sebelum 26 Okt 2026 (super. 1 Nov 2026) |
| K-17 | Fallback Docling dipakai bila jalur ekstraksi utama gagal; kini internal modul Tim 1. | 27 Okt 2026 |
| K-18 | Progres diperbarui melalui polling berkala. | 27 Okt 2026 |
| K-19 | `Kontrak_Data_Tim1_Tim2` menjadi acuan kontrak ekstraksi (salinan di `docs/api/schemas/`); kontrak review request Tim 1 lama superseded. | 27 Okt 2026 |
| K-20 | Screening 2 tetap K1–K4 dengan K4 fallback; "K0 gate → K1–K12" pada Kontrak Data dianggap usang. | 27 Okt 2026 |
| K-21 | Seluruh PDF/XLSX dokumen acuan di `dokumen-pendukung` diingest, kecuali baris tabel SBM/BAS (K-28). | 27 Okt 2026 |
| K-22 | Seluruh endpoint publik memakai `/api/v1`. | Sebelum 26 Okt 2026 |
| K-23 | Checklist dikelola manual oleh ROCAN; tiga status hasil per item. | Sebelum 26 Okt 2026 |
| K-24 | `.kiro` diselaraskan dengan PRD v2; kontrak API mengatur API Tim 1; dokumen aktif dan arsip dipisah (`docs/` vs `docs/archive/`). | 27 Okt 2026 |
| K-25 | Review berjalan **otomatis** saat Satker submit/resubmit (tanpa pemicuan manual); ROCAN hanya `retry-review` dari `gagal`; hasil AI tetap wajib difinalisasi ROCAN sebelum ke Satker (bagian terakhir digantikan K-32). | 1 Nov 2026 |
| K-26 | Ekstraksi TOR/RAB + Lapis A dikerjakan modul **in-repo** Tim 1 (`app.services.ingestion_tor_rab`, fungsi `extract`/`index`), dipanggil langsung worker — bukan service HTTP. Kontrak HTTP lama diarsipkan di `docs/archive/api-team1-http-contract.md`. Collection Qdrant `tor_rab` sempat direncanakan; digantikan K-27. | 1 Nov 2026 |
| K-27 | Tidak ada retrieval TOR/RAB. Hasil ekstraksi Tim 1 sudah terbagi per bagian, jadi review memakai bagian yang relevan per item checklist; bagian yang terlalu panjang dipotong tanpa embedding. Retrieval dokumen acuan memakai potongan bagian TOR sebagai query. `retrieve_tor_rab()`, `QDRANT_TORRAB_COLLECTION_NAME`, collection `tor_rab`, dan `index()` tidak diperlukan. Menggantikan rencana 11 Nov 2026 (chunk TOR di-embed dan dicari di memori). | 19 Nov 2026 |
| K-28 | Tabel BAS/SBM bersifat **statis**: Tim 1 (Tim A) mengekstraknya sekali menjadi JSON, memverifikasi hasil awal, dan melakukan lookup untuk item BAS/SBM. JSON disimpan di VPS di luar repo, bukan di PostgreSQL; fitur tabel acuan ROCAN (ekstraksi, impor, aktivasi) dihapus. Baris tabel SBM/BAS tidak masuk Qdrant; dari dokumen `sbm_bas` hanya teks peraturannya yang menjadi korpus RAG (eval: 45 dari 53 label relevan SBM adalah teks, sedangkan baris tabel 59% korpus lama). | 19 Nov 2026 |
| K-29 | Layanan Docling kampus yang dipakai adalah **Doclingo** (`https://dts-lab.web.id/doclingo`) dengan kunci agen, menggantikan layanan `/docling`. Worker mengirim PDF per 100 halaman (Doclingo tidak punya opsi rentang halaman, dan dokumen 400+ halaman gagal sebagai satu job) lalu menggabungkan JSON `DoclingDocument`; konversi lokal dengan model Docling di worker tidak dipakai lagi. Re-ingest korpus dilakukan lewat upload di aplikasi, bukan Kaggle, agar dokumen tercatat di website. | 19 Nov 2026 |
| K-30 | Setiap pengguna (semua peran) dapat **mengubah kata sandinya sendiri** lewat `POST /auth/change-password` dengan memasukkan kata sandi saat ini. Setelah berhasil, semua sesi refresh dicabut dan sesi pemanggil menerima token baru. Super Admin tetap dapat menyetel ulang kata sandi lewat `PUT /users/{id}`. | 20 Nov 2026 |
| K-31 | Fitur kurasi data (sampel SFT, ekspor dataset, halaman `/kurasi`) dikeluarkan dari MVP. SFT dilakukan terpisah oleh Tim A dan Tim B untuk model masing-masing; golden set dan evaluasi mutu menyusul setelah itu, di luar MVP. Mengubah K-10 dan K-11. Tabel `curation_*` dihapus (migration `0010`). | 23 Nov 2026 |

| K-32 | Hasil AI boleh dibaca Satker sejak `siap_diverifikasi`, dengan penanda "belum diverifikasi ROCAN" (permintaan ROCAN, diskusi pekan sebelumnya). Satker tidak melihat kategori Screening 2, keputusan, `provenance`, alasan kesalahan teknis, maupun suntingan ROCAN yang belum final; hasil final menggantikannya setelah finalisasi. Resubmisi tetap hanya dari `selesai_revisi`. Menggantikan sebagian K-25 dan FR-VER-03. | 23 Nov 2026 |
| K-33 | Pembagian pelaksana per butir checklist. **Tim A**: rule-based (Lapis A, lookup, aturan) untuk Bagian I, III, dan IV.B/C/D; LLM Tim A hanya untuk I.M-I.R, dengan teks kriteria terkunci (item bawaan, hanya bisa diaktifkan atau dinonaktifkan) karena model di-fine-tune dengan teks itu. **Tim B**: LLM atau LLM + RAG untuk item buatan ROCAN (Bagian II, IV.A, dan item baru) serta kategorisasi. ROCAN memilih bagian TOR yang dikirim ke AI pada tiap item lewat dropdown; judul TOR yang berbeda dicocokkan lewat sinonim. | 23 Nov 2026 |
| K-34 | Bentuk keluaran `extract()` Tim A ditetapkan dari keluaran nyata mereka: TOR berupa daftar `{section_title, context}` (tabel markdown di antara `[table]` dan `[/table]`), RAB berupa pohon dengan `metadata`, serta hasil Lapis A `{ruleset_version, items}` (usulan). Menggantikan `team1-extraction.schema.json` v1.0 (K-19). Nomor halaman TOR tidak diminta. Rinciannya di `docs/api/team-a-extraction.md`. | 23 Nov 2026 |
| K-35 | Jumlah resubmisi (revisi) Satker **tidak dibatasi**, atas permintaan ROCAN. Sebelumnya maksimal 3 kali (`MAX_RESUBMISI`, OQ-08). Pemeriksaan batas dan variabel `MAX_RESUBMISI` dihapus; `resubmission_count` tetap dicatat sebagai informasi. Resubmisi tetap hanya dari `selesai_revisi` dan dari versi terbaru. `.kiro/specs` (Property 4, Batas Resubmisi) belum diselaraskan; menunggu izin pemilik. | 7 Des 2026 |

## 20. Perbedaan PRD v2 dengan Kondisi Sebelumnya

Pada 27 Oktober 2026, `.kiro/specs/tor-rab-review-system/` (requirements, design, tasks) telah diselaraskan dengan seluruh baris di bawah. Kolom "Kondisi sebelumnya / runtime" menggambarkan **runtime backend** dan dokumen lama; penutupan selisih runtime dilacak di `.kiro/.../tasks.md` dan `docs/api/runtime-status.md`.

| Topik | Kondisi sebelumnya / runtime | PRD v2 |
|---|---|---|
| Prefix API | Runtime dan sebagian dokumen memakai `/api/...` | `/api/v1` (K-22) |
| Pemicu review | Model lama: pemicuan manual ROCAN | **Otomatis** saat submit; ROCAN hanya `retry-review` dari `gagal` (K-25) |
| Field pengajuan | Runtime: `nama_program`, `master_ro_id`, `deskripsi_program` | §7.3 |
| Master RO | `.kiro` requirements: daftar statis RO dengan kode dan deskripsi, dikelola ROCAN | Dataset hierarki per tahun (K-14) |
| Ekstraksi TOR/RAB | Model lama: service API Tim 1 via HTTP | Modul **in-repo** Tim 1 `extract`/`index`; fallback Docling internal (K-26, K-17) |
| Ingestion dokumen acuan | Ditunda pada dokumen produk sebelumnya | Masuk MVP (K-02) |
| Tabel acuan BAS/SBM | Tidak ada | Masuk MVP (K-07) |
| Progres | `.kiro` design dan tasks: SSE | Polling (K-18) |
| Kontrak Data Tim 1 | Screening 2 "K0 gate → K1–K12" | K1–K4 (K-20) |
| Unit akun | Tidak ada | Wajib untuk Satker (K-05, K-06) |

## 21. Dokumen yang Digantikan

PRD v2 menggantikan dokumen berikut. Dokumen tersebut dipindahkan ke `docs/archive/` dan tidak lagi menjadi acuan:

- `docs/archive/prd-v1.md` (sebelumnya `docs/product/PRD_Sistem_Review_TOR_RAB.md`)
- `docs/archive/review-strategy.md` (sebelumnya `docs/product/STRATEGI_REVIEW_CHECKLIST.md`) — prinsip metode per jenis pemeriksaan (§2–§3) tetap relevan sebagai referensi teknis sepanjang tidak bertentangan dengan PRD v2.
- `docs/archive/approach-ingestion-sft.md` (sebelumnya `docs/product/RENCANA_APPROACH_REVIEW_INGESTION_SFT.md`) — rekomendasi arsitektur modular monolith dan tahapan SFT tetap relevan sebagai referensi.
- `docs/archive/team1-review-request-contract.md` dan `team1-review-request.schema.json` (sebelumnya `docs/api/team1-team2/`) (K-19).
- `docs/archive/api-contract-draft-v1.md` dan `api-route-inventory.md` — digantikan `docs/api/contract.md`.
