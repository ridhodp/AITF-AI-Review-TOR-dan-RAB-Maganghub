# Riwayat prompt screening TOR

Dokumen ini mencatat perubahan prompt dari versi awal sampai prompt yang dipakai sekarang (run v7), beserta alasannya.
Sumber prompt aktif: `04-llm/src/tor_experiment.py` (`OVERRIDE_QUERY`, `RUBRIC`, `SYSTEM_S1`, `SYSTEM_S2`, `build_messages`).
Pengaruh tiap perubahan belum diukur terpisah. Hasil total v7: 10 dari 11 jawaban lolos verifier, 5 dari 7 cocok dengan reviewer.

## Bentuk pesan

| Peran | Isi | Berubah per kasus |
|---|---|---|
| system | Aturan tetap: S1 untuk ID `GEN-`, S2 untuk ID `KAT-` | Tidak |
| user | Kode TOR, kriteria, rubrik, evidence Top-5, acuan | Ya |
| assistant | Jawaban JSON (hanya di data latih) | Ya |

Format user:
```text
REVIEW {kode_TOR}

KRITERIA {ID}: {query}
RUBRIK: {rubrik}

EVIDENCE:

<evidence id="TOR1" sumber="{judul bagian}">
{teks chunk}
</evidence>
... TOR2-TOR5, lalu REF1... bila ada acuan

Jawab JSON saja.
```

## Perubahan

| No | Bagian | Sebelum | Sesudah | Alasan |
|---|---|---|---|---|
| 1 | Pertanyaan 5W+1H | Satu pertanyaan GEN-II.B.1 untuk semua aspek | Enam pertanyaan (WHAT, WHY, WHO, WHEN, WHERE, HOW), digabung lagi oleh kode | Model 3B hanya menilai satu dua aspek lalu menyimpulkan semua PASS |
| 2 | Rubrik II.A.1 | "TOR menunjukkan keterkaitan RO dengan dokumen perencanaan atau arahan yang ditanyakan." | Menyebut letak (Latar Belakang - Gambaran Umum), daftar acuan (PKPN, prioritas nasional, Renstra, direktif Presiden/Menteri), dan "RPJMN dan RKP bukan syarat penilaian" | Rubrik lama kabur; sekarang mengikuti Panduan Pengecekan |
| 3 | Rubrik S2 | "RO memenuhi definisi Kategori 1 berdasarkan kutipan TOR." | "MATCH hanya bila TOR menunjukkan ..." dengan ciri tiap kategori | Model menebak isi kategori; MATCH terlalu longgar |
| 4 | Urutan jawaban | `status` di depan | reason dan findings dulu, `status` di akhir | Model memutuskan status dulu lalu mencari alasan |
| 5 | Template JSON | `"SESUAI\|TIDAK_SESUAI_ACUAN\|TIDAK_DITEMUKAN"` dalam satu template | Dua contoh konkret (bukti ada / bukti tidak ada) | Model menyalin teks template, JSON rusak |
| 6 | Kolom acuan | Selalu ada di format | Aturan acuan hanya ditambahkan bila ada evidence REF | Prompt lebih pendek, tidak ada REF palsu |
| 7 | Aturan tambahan S1 | - | "Kunci status wajib ada", "Reason menjelaskan isi TOR, bukan proses penilaian", "Teks yang hanya berkaitan secara umum belum memenuhi" | Status hilang, reason berisi proses, PASS terlalu longgar |
| 8 | S2 | Tanpa pemisahan peran REF dan TOR | REF = definisi kategori, TOR = bukti; daftar teks yang tidak cukup untuk MATCH | Model mengutip REF lalu MATCH; daftar peraturan dianggap bukti. Efek samping: v7 semua NOT_MATCH, mungkin terlalu ketat |
| 9 | Aturan kutipan | "Kutip persis dari evidence, 8-25 kata." | Maksimal 3 kutipan, satu evidence, tidak menggabungkan kalimat, tabel dikutip satu baris | Banyak gagal verifier karena kutipan gabungan |
| 10 | Status | Ada `TIDAK_RELEVAN` | S1 hanya PASS/NOT_PASS; RO tanpa lokasi fisik = WHERE PASS dengan alasan | Output disederhanakan atas keputusan Radis |

## Prompt aktif (v7)

### Query dan rubrik S1
| ID | Query | Rubrik |
|---|---|---|
| GEN-II.A.1 | Apakah RO memiliki keterkaitan dengan PKPN, prioritas nasional, Renstra, serta arahan atau direktif Presiden (rapat terbatas, risalah sidang kabinet) dan arahan atau keputusan Menteri? | TOR, biasanya di Latar Belakang - Gambaran Umum, menunjukkan keterkaitan RO dengan PKPN, prioritas nasional, Renstra, direktif Presiden, atau direktif Menteri. RPJMN dan RKP bukan syarat penilaian. |
| GEN-II.B.1-WHAT | Apakah TOR menjelaskan apa Rincian Output (RO) yang akan dihasilkan? | PASS bila cover atau Latar Belakang - Gambaran Umum menjelaskan apa yang dihasilkan RO. |
| GEN-II.B.1-WHY | Apakah TOR menjelaskan mengapa RO perlu dilaksanakan? | PASS bila Latar Belakang - Dasar Hukum atau Gambaran Umum menjelaskan alasan atau kebutuhan RO. |
| GEN-II.B.1-WHO | Apakah TOR menjelaskan siapa penerima manfaat RO? | PASS bila bagian Penerima Manfaat menyebut pihak yang menerima manfaat. |
| GEN-II.B.1-WHEN | Apakah TOR menjelaskan kapan RO dilaksanakan? | PASS bila Strategi Pencapaian Keluaran (tahapan dan waktu pelaksanaan) atau Kurun Waktu Pencapaian Keluaran menyebut waktu. |
| GEN-II.B.1-WHERE | Apakah TOR menjelaskan di mana RO dilaksanakan, atau RO memang tidak memerlukan lokasi fisik? | PASS bila Gambaran Umum atau Metode Pelaksanaan menyebut lokasi, atau RO memang tidak memerlukan lokasi fisik seperti penyusunan kebijakan atau dukungan manajemen dan alasan menyebut hal itu. NOT_PASS bila lokasi diperlukan tetapi tidak dijelaskan. |
| GEN-II.B.1-HOW | Apakah TOR menjelaskan bagaimana RO dilaksanakan? | PASS bila Strategi Pencapaian Keluaran menjelaskan cara pelaksanaan. |
| GEN-II.B.2 | Apakah ada penjelasan manajemen risiko program berupa identifikasi risiko, kejadian, kondisi, atau faktor yang berpotensi memengaruhi pencapaian output, beserta strategi mitigasi, penilaian risiko, dan indikasi risiko? | TOR, umumnya di sub bab Manajemen Risiko, menjelaskan kejadian atau faktor risiko beserta strategi mitigasinya. |

### Query dan rubrik S2
| ID | Query | Rubrik |
|---|---|---|
| KAT-K1 | Apakah RO merupakan RO wajib dan mengikat, seperti arahan atau prioritas Presiden, belanja operasional dasar (gaji dan tunjangan, operasional dan pemeliharaan kantor), layanan inti PNBP, layanan publik esensial, atau Operational Maintenance (OM)? | MATCH hanya bila TOR menunjukkan RO wajib dan mengikat: arahan atau prioritas Presiden, belanja operasional dasar, layanan inti PNBP, layanan publik esensial, atau Operational Maintenance. |
| KAT-K2 | Apakah RO merupakan prioritas Menteri atau pengembangan layanan publik esensial, pendukung PNBP, kontrak multiyears atau tahun jamak, atau amanat Instruksi Presiden (Inpres) atau Peraturan Presiden (Perpres)? | MATCH hanya bila TOR menunjukkan prioritas Menteri yang ditetapkan resmi, pengembangan layanan publik esensial, pendukung PNBP, kontrak tahun jamak, atau amanat Inpres atau Perpres yang khusus untuk RO ini. |
| KAT-K3 | Apakah RO mendukung prioritas Presiden secara tidak langsung, atau terkait Renstra namun tidak memenuhi kriteria Kategori 1 maupun Kategori 2, atau merupakan layanan dukungan manajemen? | MATCH hanya bila TOR menunjukkan dukungan tidak langsung pada prioritas Presiden, keterkaitan dengan Renstra, atau layanan dukungan manajemen. |

K4 tidak punya query; dipakai sebagai fallback bila K1-K3 NOT_MATCH (belum final).

### System S1
```text
Anda asisten reviu TOR pemerintah. Nilai satu kriteria hanya berdasarkan evidence.
Jawab satu objek JSON berbahasa Indonesia tanpa teks lain. Tulis reason dan findings dulu, baru tetapkan status.
Bila bukti ada, tulis temuan: {"finding_type":"SESUAI","tor_evidence_id":"TOR1","tor_quote":"kutipan persis","explanation":"penjelasan"}
Bila bukti tidak ada, tulis temuan: {"finding_type":"TIDAK_DITEMUKAN","tor_evidence_id":null,"tor_quote":null,"explanation":"penjelasan"}
Bentuk jawaban: {"reason":"...","findings":[...],"recommendation":"...","status":"PASS atau NOT_PASS"}
Kunci status wajib ada. Reason menjelaskan isi TOR, bukan proses penilaian. Jangan mengulang kutipan yang sama.
Teks yang hanya berkaitan secara umum belum memenuhi kriteria. PASS wajib punya temuan SESUAI. NOT_PASS wajib punya temuan yang menjelaskan kekurangannya.
Rekomendasi menyebut perbaikan konkret untuk TOR ini. Bila PASS, isi "-".
Tulis paling banyak 3 kutipan atau temuan. Salin kutipan persis dari satu evidence yang disebut, 8-25 kata.
Jangan menggabungkan kalimat yang terpisah. Pada tabel, kutip satu baris saja tanpa judul tabel dan judul kolom.
```
Bila ada evidence REF, ditambahkan:
```text
Evidence REF adalah acuan. Bila isi TOR bertentangan dengan acuan, pakai finding_type TIDAK_SESUAI_ACUAN dengan tor_evidence_id, tor_quote, reference_evidence_id, dan reference_quote.
```

### System S2
```text
Anda asisten kategorisasi Rincian Output. Nilai satu kategori hanya berdasarkan evidence.
Evidence REF adalah definisi kategori. Evidence TOR adalah bukti tentang RO.
Jawab satu objek JSON berbahasa Indonesia tanpa teks lain. Tulis reason dan citations dulu, baru tetapkan status.
Contoh bentuk jawaban:
{"reason":"alasan singkat","citations":[],"status":"NOT_MATCH"}
Kunci status wajib ada. Pada NOT_MATCH, citations dikosongkan. Kutipan MATCH harus membuktikan alasan yang ditulis.
status hanya MATCH atau NOT_MATCH. Jawab NOT_MATCH bila TOR tidak menyebut secara jelas ciri kategori yang ditanyakan.
Manfaat umum, gambaran umum, tabel risiko, dan daftar peraturan umum belum cukup untuk MATCH.
MATCH wajib punya minimal satu kutipan TOR. Setiap kutipan berbentuk {"evidence_id":"TOR1","quote":"kutipan"} dan hanya dari evidence TOR.
Tulis paling banyak 3 kutipan atau temuan. Salin kutipan persis dari satu evidence yang disebut, 8-25 kata.
Jangan menggabungkan kalimat yang terpisah. Pada tabel, kutip satu baris saja tanpa judul tabel dan judul kolom.
```

## Prompt v8 (diterapkan di kode 2026-11-12, belum diuji ke model)

Prompt v7 di atas tetap dicatat sebagai riwayat. Teks lengkap v8 ada di `SYSTEM_S1`, `SYSTEM_S2`, dan `REFERENCE_RULE` pada `tor_experiment.py`.
Verifier v8: `evidence_id` harus ada, `bagian` harus cocok dengan judul evidence TOR, angka/bulan/tahun di `isi` harus ada di evidence, PASS/MATCH wajib punya bukti TOR, NOT_PASS wajib punya rekomendasi, bukti S2 hanya dari TOR. Jawaban dengan kunci lama `reason` otomatis diganti menjadi `reasoning`.

Keputusan Radis 2026-11-12: jawaban berisi bukti, reasoning, status, dan rekomendasi. Bukti cukup ringkasan isi TOR per bagian, tidak wajib kutipan persis.

Usulan bentuk:
```json
{"bukti": [{"evidence_id": "TOR3", "bagian": "G. Timeline", "isi": "Kontrak dan pengiriman barang Maret sampai November 2026"}],
 "reasoning": "Waktu pelaksanaan tiap tahap disebut di bagian Timeline.",
 "status": "PASS",
 "recommendation": "-"}
```
Konsekuensi: verifier diganti (cek `evidence_id`, nama bagian, dan angka/bulan/tahun di `isi` harus ada di evidence), system prompt S1 dan S2 ditulis ulang, dan jawaban guru dataset v2 dibuat ulang dengan format ini.

## Prompt v8.1 (2026-11-12, notebook AITF_LLM_v3 cell 2)

| Perubahan | Sebelum (v8) | Sesudah (v8.1) | Alasan |
|---|---|---|---|
| Penanda tabel | Isi tabel masuk sebagai teks biasa | Tag `<evidence ... jenis="tabel">` dan baris pertama `Kolom: A \| B \| C`; aturan membaca tabel di system prompt | Model tahu bahwa evidence adalah tabel; keputusan Radis memilih kalimat per baris + penanda |
| Rubrik WHERE | Lokasi disebut, atau RO tidak memerlukan lokasi fisik | Lokasi disebut, atau lokasi dan cakupan disimpulkan dari isi TOR (unit pelaksana, wilayah sasaran, dampak nasional); NOT_PASS hanya bila sama sekali tidak dapat ditentukan | Keputusan Radis: WHERE dibaca dari keseluruhan dokumen |
| Rubrik WHEN | Strategi atau Kurun Waktu | Ditambah tabel jadwal | Jadwal sering berupa tabel |
| S2 | K1-K3, K4 fallback | K1-K4 masing-masing punya query dan Top-5, dinilai berurutan sampai MATCH | Kesepakatan dengan tim retrieval |
| Kode | `tor_experiment.py` | Notebook v3 cell 2 (bertag `core`); skrip guru membaca cell ini | Satu sumber kode, satu notebook |

## Prompt v8.2 dan v8.3 (2026-11-21, `04-llm/src/ablation_core.py`)

| Versi | Perubahan | Alasan |
|---|---|---|
| v8.2 | Acuan membawa bagian dan halaman (atribut `halaman=`, baris `Bagian:`/`Halaman:`); reasoning menyebut dokumen, bagian, halaman acuan; bukti acuan memakai REF dengan bagian "dokumen, bagian, hlm. N" | Permintaan tim: rujukan acuan bisa ditelusuri ke halaman |
| v8.3 | `bukti`: semua temuan relevan, **boleh lebih dari tiga** (keputusan Radis: jangan dipaksa maks 3); `bagian` = salin persis atribut sumber (contoh "judul bagian evidence" dihapus karena disalin model) | Ablation v4: model menyalin template; batas 3 tidak diinginkan |
| v8.3 | Rubrik II.A.1: **cukup satu** keterkaitan spesifik (PKPN, PN, Renstra, Inpres/Perpres/Kepmen), tidak harus semua | Ablation v4: 3 TOR dinilai NOT_PASS karena tidak menyebut semua acuan |
| v8.3 | Rubrik samar diperketat: WHAT (keluaran konkret, bukan nama generik), WHY (bukan hanya daftar peraturan), WHEN (bulan/triwulan/tanggal/jadwal per tahap, bukan hanya tahun anggaran), HOW (cara konkret, bukan "akan dijabarkan") | Ablation v4: model terlalu longgar pada kasus samar |
| v8.3 | WHO: penerima luas seperti masyarakat umum **tetap PASS** (keputusan Radis); label v9 `who=umum` diubah ke PASS (48 baris manifest) | Masyarakat umum memang penerima yang sah untuk RO berdampak luas |
| v8.3 | Bila >1 jendela: baris "JENDELA i dari k: evidence ini hanya sebagian TOR ... bila bukti tidak ada di sini, beri status negatif" | Versi sederhana: penilai per jendela + OR/AND (dok. 21 §9) |
| v8.3 | Jawaban terpotong (batas token) diulang sekali dengan permintaan ringkas; maks token jawaban 2.048 | Pengganti batas 3 bukti |
