# Strategi Review TOR/RAB Berdasarkan Checklist Klien

> **SUPERSEDED (27 Oktober 2026)** — Digantikan oleh `docs/prd.md`. Prinsip metode per jenis pemeriksaan (§2–§3) tetap dapat dirujuk sepanjang tidak bertentangan dengan PRD v2. Catatan: Screening 2 yang berlaku mengacu sheet `Screening 2 baru`; Docling/ingestion tidak lagi ditunda.

Status: diperbarui mengikuti workbook dan keputusan pengguna; dokumen turunan, bukan perubahan `.kiro`. Sumber: `dokumen-pendukung/Checklist Reviu Analisis (1) (2).xlsx`, sheet `Screening satu` dan `Screening 2`. ROCAN mengelola checklist secara manual pada MVP; impor/parsing XLSX ditunda. Docling/chunking ditunda sebagai topik evaluasi teknis terpisah.

## 1. Bentuk checklist yang ditemukan

### Screening 1
Tiga bagian tematik terlihat dalam sheet yang sama:
- Bagian I: kelengkapan/format TOR, mencakup identitas/perencanaan (K/L, unit, program, sasaran, indikator, kegiatan, KRO/RO, volume/satuan), latar belakang/dasar hukum/gambaran umum, penerima manfaat, strategi/tahapan/waktu, kurun waktu, biaya, risiko, penanggung jawab/tanda tangan dan NIP.
- Bagian II: kualitas substantif program: keselarasan PKPN/PN/Renstra/direktif, kerangka logis, alignment sasaran-output-indikator-target, hubungan komponen dengan RO, SMART, 5W+1H, risiko dan mitigasi.
- Bagian III: kelengkapan/format RAB: identitas K/L/unit, kegiatan, sasaran/indikator, KRO/RO, volume, satuan ukur, alokasi dana, penanggung jawab/tanda tangan, NIP.
- Bagian IV: RAB terhadap TOR dan ketentuan: traceability kebutuhan biaya ke TOR, kode BAS, batas harga satuan terhadap SBM tahun berjalan, serta proporsi biaya pendukung maksimal 30% menurut definisi daftar pada checklist.

Catatan pembacaan: header berada di kolom berbeda dan ada baris pertanyaan/kriteria yang memakai sel kosong untuk mewarisi konteks baris sebelumnya. Untuk input manual MVP, ROCAN memasukkan item dan relasi sub-checklist secara eksplisit; parser XLSX tidak dibuat. Kriteria I.M.1 memiliki subkriteria I.M.2/I.M.3; I.O.1 memiliki I.O.2/I.O.3. Untuk bagian II, gunakan kode sub-checklist sebagaimana tertulis (misalnya II.B.1 dan II.B.2); jangan menyatakan ada kode berulang. Simpan ID internal stabil terpisah dari kode tampilan agar relasi/audit terjaga.

### Screening 2
- Screening 2 memuat satu cek kategorisasi yang menawarkan kategori 1–4 (baris bernomor 1.0–4.0), bukan 12 pertanyaan.
- Baris kategori 1–3 berisi deskripsi kriteria, contoh penjelasan di TOR, dan referensi. Kategori 4 berfungsi sebagai fallback bila RO tidak masuk kategori 1–3.
- Workbook menyebut klaim kategori perlu didukung bukti; rincian bukti yang harus dicantumkan pada hasil mengikuti keterangan checklist. ROCAN memverifikasi rekomendasi. Jangan memperlakukan setiap kategori sebagai checklist mandiri.

## 2. Prinsip review

1. Jalankan screening kelengkapan lebih dulu. Temuan field yang tidak ada biasanya deterministic; jangan gunakan LLM untuk menggantikan pencarian heading/field.
2. Lanjutkan ke penilaian kualitas setelah bagian/bukti yang relevan ditemukan. Jika pemeriksaan gagal secara teknis, gunakan `Terjadi Kesalahan pada proses` dan jelaskan kendalanya; jika dokumen tidak memenuhi kriteria gunakan `Tidak Sesuai atau perlu revisi`.
3. Pisahkan pemeriksaan TOR, pemeriksaan RAB, cross-document TOR↔RAB, dan klasifikasi urgensi agar output dan evidence jelas.
4. Untuk penilaian yang merujuk sumber regulasi, gunakan hanya dokumen acuan aktif/terverifikasi. RAG menemukan potongan yang relevan; model tidak boleh mengarang isi atau menganggap nama regulasi dalam checklist sudah menjadi evidence.
5. Field bukti/provenance yang wajib mengikuti kolom dan keterangan pada item checklist. Provenance berarti asal temuan dapat ditelusuri (dokumen, halaman/lokasi, kutipan bila checklist memerlukannya, dan sumber acuan untuk klaim regulasi). Jangan menambah field wajib yang tidak disyaratkan checklist. Jika bukti yang diwajibkan tidak tersedia atau tak dapat diverifikasi, jangan menyatakan verdict pasti; catat kendala untuk verifikasi ROCAN.
6. ROCAN tetap pengambil keputusan final. Hasil AI hanya rekomendasi, dengan Hasil_AI tidak berubah dan koreksi/override masuk Hasil_Final serta audit trail.

## 3. Klasifikasi metode per kelompok kriteria

| Kelompok checklist | Metode utama | Peran LLM/RAG | Evidence minimal |
|---|---|---|---|
| Identitas eksplisit K/L, NIP, nama, tanggal, unit | RULE/NER + validasi | LLM hanya membantu bila label tidak standar; konfirmasi manusia bila ambigu | Kutipan + halaman/locator; NIP sebaiknya tidak diekspos luas |
| Keberadaan section: latar belakang, sasaran, indikator, RO, penerima manfaat, tahapan, biaya, risiko | RULE + struktur/heading, fallback semantic retrieval | LLM dapat membantu section matching bila layout berubah | Kutipan TOR/RAB + halaman; status ekstraksi |
| Kualitas sasaran/indikator SMART, logframe, 5W+1H, hubungan komponen–RO | LLM RUBRIC setelah evidence retrieval lokal | Nilai setiap dimensi terpisah; rubric AND/OR perlu ditentukan; jangan mereduksi jadi keyword match | Kutipan bagian TOR yang dibandingkan, alasan per dimensi; referensi kebijakan bila diwajibkan |
| Keselarasan PKPN/PN/Renstra/direktif | LLM+RAG dan cross-reference terstruktur | Retrieval per klaim: cari sasaran/indikator/program relevan; LLM menilai hubungan yang dinyatakan, bukan sekadar kemiripan kata | Kutipan TOR + sumber acuan, versi, halaman, hubungan eksplisit |
| KRO/RO dan nomenklatur | RULE+LOOKUP | LLM hanya untuk candidate matching saat nama berbeda; ROCAN konfirmasi | Kode/nama di TOR/RAB + record dari Master RO (master pilihan dropdown Program/Kegiatan/KRO/RO) yang dipilih pada pengajuan |
| Kelengkapan RAB dan total anggaran | RULE + table extraction | LLM membantu pemetaan kolom jika tabel bervariasi; hasil angka harus dihitung kode | Sel/tabel dan halaman sumber, nilai parsed, status confidence ekstraksi |
| Kesesuaian kebutuhan RAB dengan TOR | CROSS-DOC, table/line-item mapping + LLM rubric untuk narasi | Deterministic untuk jumlah/volume/item identik; LLM untuk justifikasi item/coverage | Baris kebutuhan TOR terhubung ke baris biaya RAB, nilai, kutipan/halaman dua dokumen |
| BAS / kodefikasi akun | RULE+LOOKUP pada master BAS versi tahun berlaku | LLM tidak menetapkan kode legal; kandidat boleh disarankan, harus divalidasi | Kode komponen, nama akun, versi BAS dan sumber resmi |
| Harga satuan vs SBM tahun berjalan | RULE+LOOKUP, tabel biaya terstruktur berdasarkan tahun/lokasi/satuan | Tidak menggunakan LLM sebagai kalkulator/pemutus batas; ekstraksi tabel hanya tahap input dan perlu validasi | item, tarif, unit, lokasi, tahun anggaran, batas SBM dan citation regulasi |
| Rasio biaya pendukung <=30% | RULE arithmetic setelah komponen terklasifikasi | LLM/lookup dapat bantu candidate classification; uncertain lines perlu ROCAN | daftar komponen yang termasuk, numerator, denominator, perhitungan dan sumber angka |
| Tanda tangan | OCR/VISUAL + human confirmation | LLM vision bukan satu-satunya bukti; jangan klaim autentikasi tanda tangan | halaman/crop/locator dan status “terdeteksi secara visual”, bukan autentik/valid |
| Kategorisasi urgensi Screening 2 | Satu rekomendasi kategori 1–4 sesuai kriteria checklist; kategori 4 fallback | Kategorisasi berdasarkan informasi dan bukti yang diminta checklist, diverifikasi ROCAN | Field bukti/alasan sesuai instruksi checklist |

## 4. Urutan eksekusi terperinci

### A. Siapkan berkas dan konteks
- Identifikasi versi dokumen, tahun anggaran, Master RO yang dipilih Satker pada dropdown pengajuan (Program/Kegiatan/KRO/RO beserta metadata Unit Eselon/prioritas), Satker/unit dan format file.
- Simpan file asli dan metadata yang diperlukan; validasi signature/ukuran sebelum diproses.
- Pekerjaan integrasi Docling dan evaluasi/perbaikan chunking ditunda; belum menjadi scope keputusan ini.
- Untuk review TOR/RAB, pastikan hasil pemeriksaan dapat merujuk lokasi bukti sebagaimana diwajibkan kriteria checklist; jangan menganggap Qdrant data-acuan sebagai sumber untuk membaca dokumen yang sedang direview.

### Pengelolaan checklist pada MVP
- User ber-role ROCAN memasukkan dan mengelola item checklist secara manual melalui antarmuka.
- Setiap item dipetakan ke jenis pemeriksaan sesuai checklist: format/kelengkapan, substansi, atau kategorisasi/urgensi. Simpan parent/sub-checklist bila ada.
- MVP tidak memerlukan parser atau import XLSX. Perubahan checklist dikelola melalui versi agar review terdahulu tetap dapat ditelusuri.

### Vocabulary status hasil per pemeriksaan
Gunakan tepat salah satu nilai berikut:
- `Sesuai`
- `Tidak Sesuai atau perlu revisi`
- `Terjadi Kesalahan pada proses`

Kesalahan teknis proses dibedakan dari penilaian dokumen yang tidak memenuhi kriteria. Jangan gunakan status tambahan seperti `sebagian`, `perlu_bukti`, atau `tidak_dapat_diperiksa` sebagai status hasil final pada kontrak ini. Informasi bukti/kendala ditulis pada alasan/field sesuai checklist.
### B. Pemeriksaan Screening 1 — TOR format/kelengkapan
Setiap item menghasilkan salah satu dari tiga status vocabulary di atas. Lokasi/field bukti dan feedback mengikuti checklist yang bersangkutan.
- Temukan section dan field spesifik dengan aturan/heading aliases; tabel diambil dalam struktur sel, bukan hanya diratakan menjadi teks.
- Validasi item eksplisit (mis. K/L harus nama resmi sesuai checklist) dengan normalization + exact/controlled match.
- Parent item (latar belakang/strategi) diringkas berdasarkan subitem; jangan hitung parent dan child sebagai kegagalan ganda.
- Tanda tangan/NIP dipisahkan: NIP dapat dicek keberadaan/format, tapi identitas tidak diverifikasi tanpa sumber master yang diizinkan; tanda tangan hanya keberadaan visual, bukan keaslian.

### C. Pemeriksaan Screening 1 — substansi TOR
- Per item, temukan evidence section terlebih dahulu, lalu evaluasi dengan rubric yang mengurai klaim, hubungan logis, target/indikator, aktor, waktu/lokasi/metode, risiko dan mitigasi.
- Keselarasan prioritas dan dasar hukum membutuhkan reference corpus: per item lakukan retrieval dari collection/dokumen aktif, filter kategori/tahun/status/jenis, lalu rerank bila perlu.

### D. Pemeriksaan Screening 1 — RAB format
- Parse tabel menjadi item terstruktur: kode/akun, uraian, volume, satuan, harga satuan, jumlah, sumber/komponen jika ada.
- Validasi total dan kelengkapan field secara deterministic. Jika OCR/table structure meragukan, tandai QA, jangan pakai angka untuk keputusan otomatis.

### E. Pemeriksaan Bagian IV — alignment dan regulasi
- Crosswalk setiap kebutuhan/aktivitas/output TOR ke komponen biaya RAB. Laporkan kebutuhan yang tidak teranggarkan, biaya tanpa justifikasi TOR, ketidaksesuaian volume/lokasi/waktu, dan perbedaan total.
- Cocokkan kode BAS ke dataset resmi versi relevan.
- Lookup SBM berdasarkan year/location/expense category/unit. Daftar regulasi dalam workbook harus dicek terhadap sumber primer dan tahun pengajuan; jangan hardcode tarif dari prompt.
- Hitung biaya pendukung / total biaya sesuai definisi checklist dan aturan inklusi. Tampilkan komponen terklasifikasi dan rumus sehingga ROCAN dapat audit.

### F. Screening 2 — kategorisasi
- Ekstrak klaim dan bukti yang dilampirkan dari TOR/RAB/lampiran.
- Jalankan satu pemeriksaan kategorisasi terhadap pilihan kategori 1–4 pada Screening 2; simpan kategori rekomendasi dan alasan sesuai kriteria pada workbook.
- Pastikan bukti yang diwajibkan untuk kategori/klaim mengikuti deskripsi checklist. Kategori 4 menjadi fallback bila RO tidak memenuhi kategori 1–3.
- Tampilkan sumber/lokasi bukti sebagaimana disyaratkan checklist. Kategorisasi adalah rekomendasi yang diverifikasi ROCAN.

### G. Human review dan feedback
- Tampilkan temuan dipisah per bagian/level severity, lengkap dengan evidence dan halaman, confidence ekstraksi terpisah dari confidence judgment.
- ROCAN menerima/menolak/mengedit setiap temuan dengan alasan singkat; Hasil_AI immutable, Hasil_Final terpisah.
- Catat override sebagai data evaluasi hanya setelah pemeriksaan/approval, tidak otomatis sebagai SFT.

## 5. Output per item yang disarankan

Contoh format konseptual (field bukti aktual mengikuti item checklist):

```json
{
  "item_id": "internal-stable-id",
  "client_code": "IV.C.1",
  "inspection_type": "format|substansi|kategorisasi",
  "status": "Sesuai|Tidak Sesuai atau perlu revisi|Terjadi Kesalahan pada proses",
  "finding": "Ringkasan hasil sesuai kriteria checklist",
  "evidence": [{"document": "TOR.pdf", "page": 4, "quote": "Kutipan jika diwajibkan checklist"}],
  "reference": [{"document": "Dokumen acuan", "page": 12, "quote": "Kutipan jika diwajibkan checklist"}],
  "fix_suggestion": null
}
```

Contoh ini ilustratif, bukan schema final dan bukan perintah agar semua item memiliki field `evidence` atau `reference`. Simpan/isi field yang disyaratkan oleh masing-masing item checklist. Jangan mengeluarkan angka confidence kalibrasi tanpa evaluasi.

## 6. Data acuan yang perlu tersedia/ditata

Workbook menyebut antara lain PMK 41/2026, PMK 32/2025 untuk 2026, dokumen/Kepmen, draf Kepmen, daftar KRO pada SEB No. 6/2025 dan 3/MK/AG/2025, Kepdirjen Perbendaharaan terkait BAS, serta regulasi SBM untuk tahun berikutnya. Penyebutan ini adalah fakta yang terbaca dari workbook, bukan konfirmasi hukum bahwa nomor/tanggal/versi tersebut benar atau berlaku. Sebelum indexing/automated judgment:
- verifikasi dokumen primer, tanggal berlaku, tahun anggaran, perubahan/pencabutan;
- klasifikasikan status (resmi/berlaku/draf/rujukan historis) dan organisasi pemilik;
- simpan versi efektif, judul, pasal/lampiran, halaman, checksum dan sumber URL/file;
- jangan campur draf Kepmen dengan regulasi final tanpa label dan instruksi penggunaan;
- siapkan tabel terstruktur untuk BAS, SBM, KRO/RO dan aturan 30%, karena exact lookup/calculation lebih dapat diaudit daripada retrieval naratif.

## 7. Keputusan dan catatan yang masih terbuka

Keputusan pengguna yang sudah ditetapkan:
- MVP checklist dimasukkan dan dikelola manual oleh ROCAN; parser/import XLSX ditunda.
- Screening 2 adalah satu pemeriksaan kategorisasi dengan pilihan Kategori 1–4; Kategori 4 adalah fallback.
- Gunakan kode sub-checklist pada Bagian II (misalnya II.B.1 dan II.B.2); tidak menandai kode itu sebagai duplikat.
- Vocabulary hasil per pemeriksaan: `Sesuai`, `Tidak Sesuai atau perlu revisi`, `Terjadi Kesalahan pada proses`.
- Bukti/lokasi/provenance wajib mengikuti instruksi item checklist; tidak menambah field wajib seragam yang tidak diminta checklist.
- Integrasi Docling dan evaluasi/perbaikan chunking ditunda.

Catatan yang tetap perlu aturan operasional sebelum otomatisasi penuh:
1. Rumus/definisi komponen dan denominator pada batas 30% biaya pendukung, jika belum rinci di checklist yang disetujui.
2. Sumber data resmi dan versi tahun berlaku untuk KRO, BAS, SBM serta dokumen acuan.
3. Apakah dokumen lampiran terpisah diterima sebagai bukti dan bagaimana dihubungkan ke request.
4. Apa tindakan UI/proses jika kriteria tidak dapat dinilai karena bahan input tidak tersedia; gunakan status vocabulary yang disetujui, dengan detail kendala pada penjelasan.
5. Apakah hasil perlu skor agregat/severity atau cukup status dan feedback per item.

Catatan implementasi: kode referensi/ketentuan dalam workbook perlu diverifikasi terhadap sumber primer sebelum dipakai sebagai dasar keputusan otomatis. Human review ROCAN tetap menjadi pengendali hasil final.

## 8. Rencana implementasi yang sesuai checklist

1. Bangun CRUD checklist manual yang hanya dapat dikelola role ROCAN; tidak ada import/parser XLSX pada MVP.
2. Simpan stable internal ID, kode checklist yang ditampilkan, tipe pemeriksaan, isi kriteria, parent/sub-checklist, serta field bukti/feedback yang ditentukan oleh item checklist.
3. Terapkan vocabulary status yang disetujui secara persis: `Sesuai`, `Tidak Sesuai atau perlu revisi`, `Terjadi Kesalahan pada proses`.
4. Screening 2 menjadi satu pemeriksaan rekomendasi Kategori 1–4; Kategori 4 fallback. Simpan alasan dan bukti sesuai keterangan checklist; ROCAN memverifikasi.
5. Implementasikan pemeriksaan deterministik untuk hal yang dapat dicek secara pasti, seperti keberadaan field dan perhitungan, berdasarkan kriteria item yang dikonfigurasi.
6. Untuk substansi, gunakan dokumen acuan terverifikasi bila tersedia; sertakan provenance/lokasi bukti sesuai checklist.
7. Integrasi Docling dan evaluasi/perbaikan chunking ditunda dan bukan acceptance gate untuk perubahan ini.
8. Uji role ROCAN, CRUD/versioning checklist, validasi status, output per item, bukti yang disyaratkan, dan alur review frontend/API.
9. Siapkan golden set dokumen TOR/RAB yang dinilai ahli sebelum mengklaim kualitas/akurasi review.

## 9. Keputusan arsitektur yang disarankan

- Pertahankan FastAPI modular monolith + Celery queues; tidak perlu microservices saat ini.
- Checklist MVP dikelola manual oleh ROCAN; XLSX import/parser ditunda. Integrasi Docling dan evaluasi/perbaikan chunking juga ditunda.
- Review TOR/RAB: keluaran merujuk lokasi bukti sesuai instruksi checklist; Qdrant digunakan untuk pencarian dokumen acuan relevan.
- Simpan angka/kode regulasi dalam tabel terstruktur versioned untuk lookup; embedding bukan satu-satunya sumber kebenaran tarif dan BAS.
- Gunakan LLM hanya untuk penilaian yang membutuhkan interpretasi; bukan untuk arithmetic atau keputusan legal final.
- SFT ditunda sampai ada kumpulan output ROCAN-approved yang cukup dan berizin; bukan bagian MVP.
