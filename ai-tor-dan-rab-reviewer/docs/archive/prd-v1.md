# Product Requirements Document (PRD)

> **SUPERSEDED (27 Oktober 2026)** — Dokumen ini digantikan oleh `docs/prd.md` dan disimpan sebagai arsip. Jangan dijadikan acuan pengembangan.

## Sistem Ulasan TOR dan RAB Berbasis RAG

Status dokumen: Draft turunan, diperbarui mengikuti keputusan pengguna; belum mengubah `.kiro`.
Basis: `.kiro/specs/tor-rab-review-system/requirements.md`, `design.md`, dan `tasks.md`, diselaraskan dengan keputusan produk terbaru.
Catatan: Keputusan MVP checklist, status hasil, kategorisasi Screening 2, prefix API `/api/v1`, field pengajuan Satker, hak akses progress, dan penggunaan Docling service kampus dicatat di dokumen ini. `.kiro` tetap belum diselaraskan.

## 1. Ringkasan Produk

Sistem ini adalah aplikasi web untuk mengelola pengajuan dokumen Terms of Reference (TOR) dan Rincian Anggaran Biaya (RAB), melakukan review berbantuan AI terhadap checklist dan dokumen acuan, lalu menyediakan ruang bagi ROCAN untuk memverifikasi hasil sebelum disampaikan ke Satker. Sistem harus menjaga jejak audit dengan memisahkan hasil AI asli (Hasil_AI) dari hasil final yang telah diedit manusia (Hasil_Final).

## 2. Masalah dan Peluang

Proses pemeriksaan TOR/RAB membutuhkan pemeriksaan format, substansi, kesesuaian antara TOR dan RAB, serta kategorisasi urgensi. Sistem ditujukan untuk membantu konsistensi dan pemantauan proses tersebut. Review AI merupakan rekomendasi untuk ROCAN; keputusan akhir tetap melewati verifikasi manusia.

## 3. Tujuan Produk

Keputusan MVP terbaru: checklist dikelola manual oleh ROCAN, hasil kategorisasi Screening 2 berupa satu pilihan Kategori 1–4, vocabulary status ditetapkan, dan integrasi Docling/chunking ditunda. Keputusan ini belum disalin ke `.kiro`.

- Memusatkan pengajuan, status, dokumen, hasil review, dan notifikasi.
- Mendukung review TOR/RAB berdasarkan checklist aktif dan dokumen acuan.
- Mengurangi kerja pemeriksaan berulang melalui ekstraksi dokumen, retrieval, dan LLM yang dapat dikonfigurasi.
- Menyediakan kontrol akses berbasis peran.
- Mempertahankan Hasil_AI asli dan riwayat resubmisi untuk audit.

### Bukan tujuan MVP yang dinyatakan dalam spesifikasi

- Menggantikan keputusan profesional ROCAN.
- Mengubah dokumen sumber atau menimpa hasil AI asli ketika ROCAN mengedit.
- Menyimpulkan akurasi sistem tanpa golden set yang dinilai ahli.

## 4. Pengguna dan Peran

| Peran | Kebutuhan utama | Hak akses utama |
|---|---|---|
| Satker | Ajukan program beserta hierarki anggaran, kategori usulan dan berkas TOR/RAB; pantau progres dan status, baca umpan balik, resubmit | Hanya mengakses pengajuan/progres dan hasil miliknya sendiri |
| ROCAN | Kelola master pilihan anggaran Program/Kegiatan/KRO/RO (Master RO), checklist dan dokumen acuan; tinjau pengajuan, picu dan verifikasi review | Mengakses seluruh pengajuan dan progres; memulai review; mengedit hasil final dan mengirimkannya |
| Super Admin | Mengelola akun dan peran pengguna | CRUD pengguna, filter berdasarkan peran, menonaktifkan akun dan mencabut sesi |

## 5. Alur Pengguna Utama

### 5.1 Login
1. Pengguna memasukkan NIP dan kata sandi.
2. Backend memvalidasi kredensial dan memberikan access token serta refresh token.
3. Frontend menerapkan protected routes dan pembatasan menu berdasarkan role.
4. Logout atau sesi tidak valid menghapus sesi dan mengarahkan pengguna ke login.

### 5.2 Pengajuan dan resubmisi Satker
1. Satker memilih hierarki anggaran RKA-K/L secara cascading: Program → Kegiatan → Klasifikasi Rincian Output (KRO) → Rincian Output (RO), lalu mengisi Tahun Anggaran.
2. Unit Eselon I, Unit Eselon II, dan Prioritas ditampilkan sebagai nilai static/mock yang tidak dapat diedit Satker; nilai sumber ditentukan aplikasi/data referensi, bukan diketik atau dipercaya dari body request.
3. Satker memilih Kategori usulan: K1 — RO Wajib; K2 — RO Prioritas Strategis; K3 — RO Strategis/Diskresioner; atau K4 — RO Non-Strategis.
4. Satker mengunggah dokumen PDF TOR dan PDF RAB. Sistem memvalidasi ekstensi, MIME, signature, ukuran, dan isi file sebelum menyimpan.
5. Pengajuan menyimpan metadata program/detail, hierarki, tahun, unit/prioritas, kategori, dokumen, dan pemilik dari identitas terautentikasi. Nilai kode serta label pilihan harus konsisten dengan reference data.
6. Sistem membuat Review_Request berstatus `menunggu_review`; pengajuan tidak memulai review AI secara otomatis.
7. Satker melihat status/progres dan riwayat hanya untuk pengajuan miliknya. Setelah `selesai_revisi`, Satker dapat mengunggah versi revisi sesuai batas konfigurasi.

Sumber data dropdown: `dokumen-pendukung/Daftar RO, KRO, Program/laporan_renja_2026(Laporan RENJA KL).csv` (berdasarkan laporan RENJA TA 2026), dengan kolom `program`, `kegiatan`, `kro`, `ro`, `unit_eselon1`, `unit_eselon2`, dan `prioritas_check`. Dropdown Program → Kegiatan → KRO → RO diturunkan dari relasi baris sumber tersebut; data Unit Eselon I/II dan prioritas juga ditampilkan read-only dari baris pilihan. Jangan menganggap file 2026 sebagai sumber tahun lain; penggunaan data TA 2027 perlu diverifikasi terhadap `laporan_renja_2027.xlsx`. Nilai persis mengikuti workbook/CSV, bukan data contoh buatan.

### 5.3 Review dan finalisasi ROCAN
1. Submission Satker tidak memulai AI review. ROCAN memeriksa pengajuan dan secara eksplisit memicu review.
2. Setelah dipicu, worker otomatis menjalankan pipeline review terkonfigurasi secara asynchronous; ROCAN tidak memanggil tiap tahap satu per satu.
3. Untuk dokumen TOR/RAB, worker memanggil Docling service HTTP yang disediakan kampus untuk ekstraksi dan chunking. Aplikasi tidak men-deploy Docling sendiri. Service tersebut diketahui lambat; latency diukur per tahap dan progres extraction/chunking ditampilkan terpisah. Detail endpoint, timeout, task lifecycle, dan strategi retry wajib mengikuti kontrak aktual service kampus.
4. Sistem mengambil checklist aktif dan potongan referensi relevan, lalu menjalankan review.
5. Sistem menyimpan progres dan Hasil_AI.
6. ROCAN membandingkan Hasil_AI dengan Hasil_Final, mengedit per item, kemudian memilih hasil akhir `selesai_revisi` atau `selesai_disetujui`.
7. Sistem mengirim notifikasi in-app dan email kepada Satker.

### 5.4 Ingesti dokumen acuan (fitur lanjutan; integrasi ditunda)
Arah arsitektur yang direncanakan adalah ingestion asinkron dokumen acuan. Integrasi Docling serta evaluasi/perbaikan chunking ditunda dan belum menjadi scope MVP yang disepakati pada keputusan checklist saat ini. Tahap operasional, kontrak layanan dan kesiapan fitur ini harus dikonfirmasi sebelum dinyatakan siap.

### 5.5 Pengelolaan checklist
Pada MVP, hanya user ber-role ROCAN yang dapat memasukkan/mengelola item checklist secara manual melalui aplikasi. Item dapat dikelompokkan sebagai format/kelengkapan, substansi, atau kategorisasi/urgensi serta mempertahankan relasi parent/sub-checklist dan kode tampilan dari checklist. Import/parser XLSX ditunda. Versi checklist aktif dan riwayatnya tetap dapat ditelusuri.

## 6. Ruang Lingkup Fungsional

### 6.1 Autentikasi dan keamanan
- Login dengan NIP dan password; pesan kegagalan generik berbahasa Indonesia.
- Refresh token dengan rotasi dan logout yang mencabut sesi.
- RBAC pada semua endpoint dan protected routes frontend.
- Soft-delete akun serta pencabutan sesi terkait.
- Validasi file dan pembatasan ukuran upload.

### 6.2 Manajemen pengguna
- Daftar pengguna dengan filter role.
- Buat, edit, dan nonaktifkan pengguna.
- NIP unik; duplikasi ditolak.

### 6.3 Review_Request
- Pengajuan program beserta hierarki Program → Kegiatan → KRO → RO, tahun anggaran, Unit Eselon I, Unit Eselon II, Prioritas, kategori usulan K1–K4, serta file TOR dan RAB PDF.
- Pilihan hierarki anggaran disajikan bertingkat/cascading. Unit Eselon I, Unit Eselon II, dan Prioritas merupakan nilai static/mock yang tidak dapat diedit Satker.
- Kategori usulan: K1 — RO Wajib; K2 — RO Prioritas Strategis; K3 — RO Strategis/Diskresioner; K4 — RO Non-Strategis.
- Submission tidak memicu review AI; ROCAN memicu review secara eksplisit dan worker menjalankan pipeline otomatis/asinkron.
- Daftar sesuai peran: Satker hanya melihat pengajuan/progres/hasil miliknya; ROCAN melihat seluruh pengajuan/progres. Backend wajib menerapkan pemeriksaan ownership.
- Resubmisi menggunakan parent/version dan batas konfigurasi; dokumen dan versi lama menjadi riwayat audit.
- State machine: `menunggu_review → dalam_proses → siap_diverifikasi` atau `gagal`; dari `siap_diverifikasi` ke `selesai_revisi` atau `selesai_disetujui`; dari `selesai_revisi` dapat kembali ke `menunggu_review` melalui resubmisi.

### 6.4 Checklist
- MVP: ROCAN memasukkan dan mengelola checklist secara manual; tidak ada parser/import XLSX.
- Klasifikasikan item mengikuti checklist: format/kelengkapan, substansi, atau kategorisasi/urgensi; pertahankan kode tampilan dan relasi parent/sub-checklist.
- Simpan versi/riwayat dan pastikan hanya satu versi aktif.
- Field bukti, locator, sumber ketentuan, dan feedback mengikuti keterangan item pada checklist; jangan mewajibkan field seragam di luar checklist.
- Status hasil per pemeriksaan: `Sesuai`, `Tidak Sesuai atau perlu revisi`, atau `Terjadi Kesalahan pada proses`.

### 6.5 Hierarki anggaran dan kategori usulan
- Form Satker memakai cascading Program → Kegiatan → Klasifikasi Rincian Output (KRO) → Rincian Output (RO); pilihan anak harus sesuai parent yang dipilih.
- Tahun Anggaran wajib diisi.
- Unit Eselon I, Unit Eselon II, dan Prioritas ditampilkan read-only dan tidak dapat diedit Satker; nilainya diturunkan dari baris hierarchy yang dipilih pada dataset referensi TA 2026, bukan diisi bebas di formulir. Gunakan mock/static hanya sebagai cara penyajian sementara, bukan sumber nilai yang dibuat-buat.
- Kategori wajib dipilih: K1 (RO Wajib), K2 (RO Prioritas Strategis), K3 (RO Strategis/Diskresioner), K4 (RO Non-Strategis).
- File hierarki cascading `dokumen-pendukung/Daftar RO, KRO, Program/laporan_renja_2026(Laporan RENJA KL).csv` menjadi sumber data dropdown TA 2026; baris dataset menghubungkan Program/Kegiatan/KRO/RO dan Unit Eselon I/II serta `prioritas_check`. Untuk TA lain, pilih dataset tahun yang sesuai dan validasi sebelum dipakai.

### 6.5 Master RO — master pilihan dropdown pengajuan Satker
- Istilah `Master RO` di seluruh dokumentasi proyek berarti master data anggaran untuk dropdown pengajuan Satker: Program → Kegiatan → KRO → RO, dengan metadata Unit Eselon I, Unit Eselon II, dan Prioritas terkait.
- Master RO bukan dokumen acuan/RAG, bukan hasil review, dan bukan CRUD entitas RO terpisah dari hierarchy. Record harus mempertahankan relasi satu baris sumber agar metadata dan seluruh level dropdown konsisten.
- Dataset TA 2026 saat ini bersumber dari `dokumen-pendukung/Daftar RO, KRO, Program/laporan_renja_2026(Laporan RENJA KL).csv`. Pemeliharaan/impor dilakukan role berwenang; Satker hanya membaca pilihan dan mengajukan program.
- Endpoint/data Master RO menyediakan pilihan untuk dropdown cascading berdasar Tahun Anggaran yang dipilih.

### 6.7 Dokumen acuan dan retrieval (tahap lanjutan)
- Arah desain mencakup pengelolaan dokumen acuan dan retrieval dari dokumen yang disetujui/aktif.
- Ingestion dokumen acuan tetap alur terpisah. Docling merupakan service HTTP eksternal yang telah disediakan kampus dan dapat dipanggil aplikasi; aplikasi tidak melakukan deployment Docling sendiri.
- Pemanggilan Docling untuk ekstraksi/chunking dokumen TOR/RAB yang diajukan merupakan tahap pipeline review setelah trigger ROCAN. Ini berbeda dari ingestion dokumen acuan.
- Integrasi Docling untuk ingestion dokumen acuan dan evaluasi/perbaikan chunking pada korpus acuan tetap ditunda; kontrak layanan serta kesiapan alurnya harus ditetapkan terpisah.
- Keterlambatan Docling adalah risiko operasional yang diketahui. Ukur latency service; tetapkan timeout, job/status polling, retry/idempotensi, dan strategi optimasi berdasarkan kontrak/API aktual, tanpa meng-host Docling sendiri.
- Model embedding dan konfigurasi indeks ditetapkan pada keputusan teknis berikutnya setelah alur ingestion dokumen acuan dilanjutkan.

### 6.8 Review AI dan verifikasi manusia
- Memeriksa format, substansi berbasis RAG, kesesuaian TOR-RAB, dan satu rekomendasi kategorisasi urgensi berdasarkan pilihan Kategori 1–4 pada Screening 2; Kategori 4 menjadi fallback.
- Hasil per kriteria menggunakan vocabulary yang telah disepakati: `Sesuai`, `Tidak Sesuai atau perlu revisi`, atau `Terjadi Kesalahan pada proses`.
- Field evidence/provenance dan feedback mengikuti instruksi item checklist. Provenance menunjukkan asal temuan (dokumen dan lokasi, serta sumber acuan bila diwajibkan), bukan field wajib seragam tambahan.
- Hasil_AI immutable; edit ROCAN tersimpan sebagai Hasil_Final.
- Tidak mengirim hasil AI secara otomatis ke Satker tanpa verifikasi/finalisasi ROCAN.

### 6.9 Notifikasi dan progres
- Notifikasi in-app bagi pengguna relevan saat status berubah.
- Email kepada Satker saat hasil final dikirim.
- Notifikasi kepada ROCAN ketika ingestion dokumen acuan selesai.
- NotificationBell menampilkan unread dan aksi tandai dibaca.
- Satker hanya dapat melihat progress/status pengajuan sendiri; ROCAN dapat melihat progress seluruh pengajuan.
- Progress review mencatat status dan timestamp tiap tahap yang benar-benar dipersist, termasuk tahap Docling extraction/chunking dan error yang aman ditindaklanjuti. Jangan menampilkan persen/ETA tanpa pengukuran yang mendukung.
- Mekanisme penyegaran (polling atau SSE) belum diputuskan; jangan menetapkan SSE sebagai kontrak sampai disepakati.

### 6.10 Dashboard dan halaman frontend
- Dashboard adaptif per role.
- Halaman login, daftar/detail request, submit, manajemen pengguna, checklist, dokumen acuan, Master RO, editor hasil, progress indicator, notification bell.
- Semua label dan pesan UI dalam Bahasa Indonesia.

## 7. Kebutuhan Non-Fungsional

- Keamanan: JWT, RBAC, password hashing, validasi upload, isolasi data Satker.
- Integritas: transaksi untuk perpindahan status dan notifikasi; satu checklist aktif; Hasil_AI immutable.
- Keandalan: pekerjaan panjang melalui Celery; retry terbatas; status gagal dan error yang aman ditampilkan.
- Auditabilitas: simpan metadata, versioning dokumen/request/checklist, Hasil_AI dan Hasil_Final.
- Maintainability: provider LLM dapat diganti melalui interface/configuration; storage memiliki abstraksi lokal/S3-compatible.
- Observability: progres dan error per task dapat ditelusuri tanpa mengekspos rahasia atau data sensitif.
- Bahasa: antarmuka pengguna Bahasa Indonesia.
- Deployment: Docker Compose untuk development lokal; target deployment produksi dan kebijakan data perlu diputuskan.
- API: seluruh endpoint publik menggunakan prefix `/api/v1`, termasuk autentikasi, akun, submission/program, review, progress, notifikasi, checklist, master data, dokumentasi, dan health. Runtime implementation/OpenAPI harus mengikuti prefix ini; tidak ada route publik lama di luar prefix tersebut.

## 8. Entitas Data Utama

- User: NIP unik, nama, password hash, role, email, status aktif.
- Review_Request: pemilik Satker, hierarki anggaran (Program/Kegiatan/KRO/RO), tahun anggaran, Unit Eselon I/II dan Prioritas (static/mock), kategori usulan K1–K4, deskripsi, path TOR/RAB, status, versi, parent, jumlah resubmisi.
- Hasil_Review: Hasil_AI dan Hasil_Final terpisah.
- Checklist_Version: item screening 1/2, versi, aktivasi, uploader.
- Doc_Acuan: metadata dokumen, path, status ingestion, error.
- Master_RO: kode, deskripsi, status aktif.
- Notification: penerima, jenis, pesan, relasi request, status baca.
- Task_Progress: task, tahap, persentase, status dan detail error.

## 9. Integrasi dan Batas Sistem

- Frontend React/TypeScript memanggil REST API FastAPI melalui Axios.
- PostgreSQL menyimpan data transaksional dan JSON hasil review.
- Redis digunakan untuk broker Celery dan layanan sesi/cache sesuai konfigurasi.
- Celery menjalankan review asinkron, termasuk pemanggilan Docling service kampus untuk ekstraksi/chunking TOR/RAB setelah trigger ROCAN. Ingestion dokumen acuan terpisah dan status fiturnya mengikuti scope yang disetujui.
- Docling adalah HTTP service eksternal; aplikasi mengintegrasikannya melalui API dan tidak men-deploy service tersebut sendiri. Endpoint/lifecycle harus divalidasi dari OpenAPI dan respons nyata sebelum implementasi dinyatakan selesai; keterlambatan service perlu diukur dan dikelola dengan timeout/status/retry yang sesuai kontrak aktual.
- Qdrant menyimpan embeddings dan payload retrieval.
- SMTP mengirim email melalui FastAPI-Mail.
- Penyimpanan file lokal atau S3-compatible melalui FileStorageService.

## 10. Metrik Keberhasilan dan Pengujian

Metrik produk harus ditetapkan bersama stakeholder; spesifikasi belum memberi target kuantitatif. Sebelum mengklaim mutu review AI, siapkan golden set 5–10 dokumen yang telah ditinjau ahli dan ukur hasil per kategori (format, substansi, alignment, kategorisasi). Metrik kandidat:
- kelengkapan item checklist dalam output;
- precision/recall atau agreement dengan reviewer pada golden set;
- proporsi temuan dengan kutipan sumber dan halaman yang dapat diverifikasi;
- waktu dari submit ke hasil siap verifikasi;
- tingkat keberhasilan ingestion dan retrieval;
- tingkat retry/failure task;
- keberhasilan alur login, submit, review, edit, finalisasi, resubmit, notifikasi;
- defect keamanan akses lintas peran.

Quality gates: unit tests, property tests backend Hypothesis, frontend Vitest/fast-check, integration tests dengan PostgreSQL/Qdrant/Celery, dan E2E UI-to-API. Checkbox task hanya ditandai selesai setelah kriteria dan test yang relevan lulus.

## 11. Asumsi dan Keputusan yang Masih Dibutuhkan

1. Deployment on-premise/cloud, aturan data dan apakah dokumen boleh dikirim ke layanan eksternal/LLM pihak ketiga.
2. Provider LLM final dan kontrak API model custom; OpenAI/Ollama sesuai desain masih pilihan, bukan keputusan final.
3. Golden set dokumen dan reviewer ahli yang menyetujui label.
4. Definisi terukur kategori urgensi dan rubric tiap item checklist.
5. Kebijakan resubmisi, ukuran maksimum, retensi file, audit log, dan pemulihan data.
6. Penyimpanan token browser: tasks menyebut memory/httpOnly cookie sebagai opsi; perlu keputusan keamanan dan implementasi konsisten.
7. SLA, volume dokumen, jumlah pengguna bersamaan, ukuran dokumen, target performa.
8. Email provider/SMTP dan lingkungan uji seperti MailHog.
9. Jika ingestion dokumen acuan dilanjutkan: kontrak response Docling, timeout, async status, OCR, dan field bukti/provenance sesuai checklist. Docling untuk ekstraksi/chunking TOR/RAB pengajuan dipanggil setelah trigger ROCAN; kedua penggunaan Docling ini jangan dicampur.
10. Kebutuhan akses ROCAN/Super Admin pada halaman dan fitur tertentu; harus diselaraskan dengan role matrix.
11. Sumber data/kode resmi Program, Kegiatan, KRO, RO dan hierarki valid; populasi static/mock Unit Eselon I/II dan Prioritas.
12. Mekanisme update progres: polling vs SSE, frekuensi, retensi task, dan batas waktu yang ditampilkan. Hak akses sudah ditetapkan: Satker hanya miliknya, ROCAN seluruhnya.

## 12. Risiko dan Mitigasi

- Kesalahan/halusinasi LLM: wajib human review, sitasi/evidence, validator output, golden set.
- Retrieval tidak relevan atau korpus kurang: uji retrieval terpisah, metadata/provenance, evaluasi dan kurasi dokumen acuan.
- Ingestion dokumen acuan gagal: retry terukur, status task, error yang dapat ditindaklanjuti, idempotensi.
- Docling lambat saat ekstraksi/chunking TOR/RAB: ukur latency service kampus, tampilkan progres per tahap, gunakan timeout/status/retry sesuai kontrak service dan hindari duplikasi job; jangan men-deploy Docling sendiri.
- Dropdown hierarki atau nilai mock tidak konsisten: validasi cascading server-side terhadap reference data; tetapkan owner dan sumber resmi sebelum production.
- Kebocoran dokumen: RBAC, isolasi peran, storage privat, validasi upload, data residency.
- Scope implementasi lebih luas dari MVP: urutkan pekerjaan melalui tasks.md dan jangan melewati checkpoint tanpa tes.
- Perbedaan spesifikasi dan implementasi: `.kiro` tetap sumber kebenaran; ubah hanya dengan izin eksplisit.

## 13. Definition of Done

Produk dapat dinyatakan siap sesuai scope yang disepakati ketika:
- seluruh task wajib pada `tasks.md` selesai atau pengecualian opsional disetujui dan dicatat;
- backend/frontend build dan seluruh unit/property/integration tests lulus;
- alur role utama diuji end-to-end pada stack terintegrasi;
- akses lintas peran, upload, notifikasi, transisi status, versi, dan audit trail terverifikasi;
- Review AI tidak berjalan setelah submission Satker saja; trigger ROCAN diperlukan untuk memulai alur Docling dan review.
- Alur Docling→ekstraksi/chunking→review TOR/RAB diuji melalui API service kampus dengan perilaku latency, timeout/status, dan retry yang terverifikasi; tidak mensyaratkan deployment Docling oleh aplikasi.
- Alur AI review→Hasil_AI→edit ROCAN→Hasil_Final→notifikasi Satker diuji;
- keputusan deployment, data legality, provider model, dan operasi disetujui stakeholder;
- dokumentasi konfigurasi, keterbatasan dan prosedur operasi tersedia.

## 14. Traceability

Sumber kebutuhan rinci dan acceptance criteria: `.kiro/specs/tor-rab-review-system/requirements.md`. Arsitektur dan komponen: `design.md`. Urutan implementasi, subtask, dan test gate: `tasks.md`. PRD ini merangkum dokumen tersebut dan tidak menggantikan atau mengubahnya.
