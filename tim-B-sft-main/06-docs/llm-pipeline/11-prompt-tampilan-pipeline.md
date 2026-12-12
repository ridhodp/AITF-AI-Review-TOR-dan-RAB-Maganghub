# Prompt: Tampilan Pipeline Screening TOR (S1 + S2)

Salin seluruh isi di bawah garis ke agent (opencode) atau ke LLM pembuat halaman.

---

## Peran
Kamu membuat **satu halaman HTML statis** (tanpa backend, tanpa CDN selain yang disebut) yang menjelaskan pipeline screening TOR/RAB tim AITF dari awal sampai akhir. Setiap tahapan **wajib** punya: (1) tujuan singkat, (2) input, (3) proses, (4) output, (5) **contoh nyata** dalam kotak kode, (6) catatan masalah/temuan bila ada.

## Sumber data (baca dulu, jangan mengarang)
- Kode: `04-llm/src/tor_extract.py`, `tor_rank.py`, `retrieval_adapter.py`, `tor_experiment.py`, `build_tor_experiment.py`
- Kontrak: `04-llm/contracts/schemas/*.json` dan `04-llm/contracts/examples/*.json`
- Data contoh: `04-llm/experiments/extracted/059.GK.7657.CAA.001.json`, `04-llm/experiments/retrieval_extracted/`, `04-llm/experiments/curated_topk_tor.v1.json`, `04-llm/experiments/reference_ii_a1.v1.json`
- Dokumen: `06-docs/llm-pipeline/09-rancangan-evidence-s1.md`, `10-brief-opencode-dataset.md`
- Dataset: `dataset/README.md`, `dataset/stats.json`, `dataset/inventory.csv`, `dataset/synthetic_meta.jsonl`, `dataset/presidio_report.md`, `dataset/extraction_audit.md`, `dataset/inputs.jsonl`, `dataset/tor_screening.v1.jsonl` (ambil 1 baris per contoh, jangan muat semua)
- Prompt per pertanyaan: konstanta `OVERRIDE_QUERY`, `RUBRIC`, `SYSTEM_S1`, `SYSTEM_S2`, `QUOTE_RULES`, `REFERENCE_RULE` dan fungsi `build_messages` di `04-llm/src/tor_experiment.py`; pertanyaan S2 di `04-llm/sft/tor_s2_kategori.json`
- Ambil contoh dari file-file itu. Jika contoh tidak ada di file, tulis **"(contoh ilustrasi)"** di atas kotaknya.

## Aturan data pribadi
- Semua contoh yang ditampilkan harus sudah dimasking: nama → `<PERSON>`, NIP → `<NIP>`, email → `<EMAIL>`, telepon → `<PHONE>`.
- Jangan ambil apa pun dari `04-llm/BDC_recovery_curated/`.

## Tahapan yang harus ditampilkan (urut)

| # | Tahap | Contoh yang wajib ditampilkan |
|---|---|---|
| 1 | **Sumber dokumen** (Drive sync: TOR, acuan, Panduan Pengecekan) | Daftar folder + jumlah dari `dataset/inventory.csv`: 241 PDF TOR, 71 duplikat, 171 TOR unik (termasuk `DCA.002` yang dipisah jadi 2), 155 `base_doc_id`; acuan (Kepmen, SBPI, 8 klaster PKPN; RPJMN/RKP tidak dipakai) |
| 2 | **Ekstraksi PDF** (`tor_extract.py`) | Sebelum/sesudah: tabel jadwal berwarna → kalimat bulan, baris tabel → kalimat, sambungan halaman digabung |
| 3 | **Chunking per section** | Satu chunk JSON dengan `section`, `text`, `page` |
| 4 | **Retrieval Top-5** (`tor_rank.py`, BM25 + bonus section, tanpa threshold) | Tabel 5 chunk teratas untuk WHEN beserta skor; tunjukkan bahwa skor rendah tetap masuk (selalu 5) |
| 5 | **Format input tim retrieval** (`tor`, `checklist`, `pengaturan`, `hasil_per_chunk_tor`) + adapter | Potongan input.zip (8 file per pertanyaan S1) → hasil `adapt()`; status evidence termasuk `EVIDENCE_NOT_RETRIEVED` (model dilewati) |
| 6 | **Presidio** (setelah Top-K, sebelum input final) | Teks sebelum vs sesudah masking + tabel entitas terdeteksi; target NIP/email 100%, nama ≥95% |
| 7 | **Prompt + rubrik S1** (8 pertanyaan: II.A.1, 5W+1H, II.B.2) | Satu prompt lengkap untuk WHERE + rubrik sesuai Panduan Pengecekan |
| 8 | **Inferensi Qwen2.5-3B-Instruct** (Colab L4, bf16, peak ±6,5 GB) | Satu jawaban mentah model (JSON) |
| 9 | **Repair + verifier** (`repair_answer`, `verify`) | Contoh jawaban rusak → diperbaiki → lolos/gagal verifikasi |
| 10 | **Agregasi S1** (8 → 3 output, PASS/NOT_PASS) | Tabel 6 aspek 5W+1H → 1 status; contoh RO tanpa lokasi fisik → WHERE PASS dengan alasan |
| 11 | **S2** (K1–K3 MATCH/NOT_MATCH, K4 fallback) | Satu input S2 + hasilnya |
| 12 | **Human-in-the-loop** | Form review + tabel model vs manusia |
| 13 | **Hasil analisis** | Lihat bagian berikut |
| 14 | **Pipeline dataset** (brief opencode) | 200 dokumen × 11 = 2.200 baris; split train/val/test; satu baris JSONL contoh |

## Tiga pipeline yang wajib di-highlight
Selain diagram 14 tahap, tampilkan **tiga diagram alur terpisah** (SVG inline, warna berbeda per pipeline), masing-masing dengan kotak yang bisa diklik:

1. **Pipeline User Prompt**: TOR PDF diunggah, lalu ekstraksi, chunking, Top-5 per pertanyaan, Presidio, dan `build_messages`. Hasilnya `messages` = system (`SYSTEM_S1`/`SYSTEM_S2`) + user (REVIEW, KRITERIA, RUBRIK, EVIDENCE `<evidence id="TOR1" sumber="...">`). Tampilkan anatomi user prompt dengan label per bagian.
2. **Pipeline Screening 1 (8 pertanyaan)**: II.A.1, WHAT, WHY, WHO, WHEN, WHERE, HOW, II.B.2. Masing-masing menjalankan Top-5, Qwen, repair, dan verify, lalu diagregasi menjadi 3 output (II.A.1, II.B.1 = gabungan 6 aspek 5W+1H, II.B.2). Tulis jelas: **Screening 1 = 8 pertanyaan → 3 output**.
3. **Pipeline Screening 2**: K1, K2, K3 (MATCH/NOT_MATCH, evidence TOR + REF definisi Kepmen), lalu **K4 sebagai fallback berbasis aturan** (bukan pertanyaan LLM) bila K1–K3 semua NOT_MATCH. Tulis jelas: **Screening 2 = 3 pertanyaan LLM + 1 aturan K4**. Tandai K4 "belum final" (lihat masalah no. 11).

## Bagian "Prompt per Query" (wajib, 12 kartu)
Satu kartu per query: 8 untuk S1, 3 untuk S2 (K1–K3), dan 1 kartu K4 yang menjelaskan aturannya (bukan prompt). Setiap kartu berisi:
- **ID dan pertanyaan**: dari `OVERRIDE_QUERY` (S1) atau `tor_s2_kategori.json` (S2).
- **Rubrik**: dari `RUBRIC[item]`.
- **Section yang dicari**: dari `SECTION_MAP` di `build_tor_experiment.py` dan `REQUIRED_SECTIONS` di `retrieval_adapter.py`.
- **Memakai acuan (REF)?** Ya untuk II.A.1 dan K1–K3, tidak untuk 5W+1H dan II.B.2 (`USES_REFERENCE`).
- **System prompt** yang dipakai (`SYSTEM_S1` atau `SYSTEM_S2`, + `REFERENCE_RULE` bila ada REF). Tampilkan system prompt lengkap cukup sekali per screening, lalu kartu cukup merujuk.
- **Input JSON**: satu kasus hasil adapter (`criterion`, `evidence[]` dengan `evidence_id`, `role`, `source`, `text`, `metadata.evidence_status`). Ambil dari `dataset/inputs.jsonl`, potong teks evidence maks 300 karakter dengan "…".
- **Output JSON**: jawaban model untuk kasus yang sama. Ambil dari `dataset/tor_screening.v1.jsonl` (pesan `assistant`). S1 berbentuk `{reason, findings[], recommendation, status}`, S2 berbentuk `{reason, citations[], status}`.
- Usahakan 12 kartu memakai **dokumen yang sama** supaya bisa dibandingkan. Bila satu status tidak muncul di dokumen itu, ambil dari dokumen lain dan tulis document_id-nya.
- Sediakan filter tab: Semua / S1 / S2.

## Bagian "Dataset Overview" (wajib)
Ambil semua angka dari `dataset/stats.json`, jangan dari ingatan. Tampilkan:
- **Kartu angka**: 200 dokumen (171 asli + 29 sintetis), 2.200 baris, 11 pertanyaan per dokumen, split train 1.815 / val 165 / test 220 baris (165 / 15 / 20 dokumen).
- **Corong inventaris**: 241 PDF, buang 71 duplikat (SHA-256 atau shingle Jaccard ≥0,95), jadi 171 unik, lalu 155 `base_doc_id`, lalu split per `base_doc_id`.
- **Tabel skenario sintetis** (11 skenario, dari `synthetic_meta.jsonl`): nama skenario, perubahan, label yang diharapkan, jumlah dokumen.
- **Sebaran label train per pertanyaan**: bar chart bertumpuk (hijau/merah, SVG atau CSS). Tandai pertanyaan yang kelas minoritasnya di bawah 30%. Saat ini ada 9: WHAT, WHY, WHO, WHEN, HOW, II.B.2 (NOT_PASS sedikit), serta II.A.1, K1, K2 (PASS/MATCH sedikit).
- **Kualitas evidence**: OK 1.696, PARTIAL 417, EVIDENCE_NOT_RETRIEVED 87.
- **Model guru**: `ag/gemini-3.8-flash-high` 1.922 baris, `cx/gpt-5.6-terra` 278 baris; semua lolos `verify`; 4 konflik dengan label skenario (`teacher_conflicts.jsonl`).
- **Gerbang**: G1 inventaris, G2 audit jadwal 10 PDF (0 bulan salah), G3 Presidio (recall 100% untuk nama/NIP/email/telepon pada 120 sampel palsu), validator 0 pelanggaran.
- **Format file training**: satu baris `train.jsonl` (`{"messages":[system,user,assistant]}`), potong konten panjang.

## Bagian "Proposisi: Kenapa dataset ini" (wajib)
Tampilkan sebagai kartu alasan, masing-masing dengan bukti (angka atau file):
1. **Data asli dari TOR Komdigi**: 171 TOR nyata 2025–2027, bukan teks karangan, jadi model belajar format dan bahasa TOR sesungguhnya.
2. **Input sama persis dengan produksi**: setiap baris dibuat lewat jalur yang sama (`tor_extract`, Top-5, Presidio, adapter, `build_messages`), jadi tidak ada beda antara data latih dan inferensi.
3. **Tidak bocor antar split**: split per `base_doc_id`, pasangan TOR 2026↔2027 dikelompokkan (`pairing_review.csv`), sintetis hanya dari dan di train.
4. **Sintetis untuk kasus langka**: 11 skenario mengisi kasus yang jarang di data asli (section hilang, jadwal rusak, RO tanpa lokasi, K1–K3 positif/negatif). Perubahannya minimal dan fakta tambahan ditandai fiktif.
5. **Jawaban bisa diverifikasi**: setiap kutipan wajib ada persis di evidence (`verify`), jadi model dilatih mengutip, bukan mengarang.
6. **Aman secara privasi**: NIP asli di 98 dokumen sumber sudah dimasking, Presidio lolos G3, validator memeriksa ulang PII.
7. **Ukuran pas untuk LoRA Qwen2.5-3B**: 1.815 baris train, rata-rata prompt ±7.600 karakter, muat di Colab L4.

Tutup dengan kotak **Keterbatasan** yang jujur: label dari model guru (belum golden), 9 pertanyaan tidak seimbang, ±13% baris jadwal `jadwal tidak terbaca`, Top-5 masih BM25.

## Bagian "Hasil Analisis" (wajib, pakai angka ini)
- v7: 10/11 lolos verifier.
- Manusia vs model: cocok 5/7 (beda di II.A.1 dan WHERE; WHAT tidak bisa dinilai; K1–K3 belum direview).
- S2: semua NOT_MATCH di v7, tidak stabil dibanding v5 (K2 MATCH).
- WHEN sekarang mengutip jadwal (efek ekstraksi tabel berwarna).
- Masalah v8 (belum dijalankan): WHERE kehilangan chunk Dasar Hukum Yogyakarta; II.A.1 kehilangan SBPI; baris tanda tangan `Yogyakarta, Juni 2025` bocor ke chunk risiko.
- Tampilkan sebagai kartu angka + tabel temuan (masalah → penyebab → rencana perbaikan).

## Bagian "Masalah & Solusi" (wajib)
Tampilkan sebagai tabel/kartu: **No · Tahap · Masalah · Dampak · Solusi · Status** (Selesai / Rencana / Perlu keputusan). Di setiap kartu tahap, tampilkan juga masalah milik tahap itu dengan link ke tabel ini. Gunakan isi berikut:

| No | Tahap | Masalah | Dampak | Solusi | Status |
|---|---|---|---|---|---|
| 1 | Ekstraksi | Tabel jadwal berwarna hilang saat ekstraksi | WHEN tidak menemukan jadwal | Sel berwarna dikonversi menjadi kalimat bulan, baris tabel menjadi kalimat | Selesai (v7) |
| 2 | Ekstraksi | Baris tanda tangan `Yogyakarta, Juni 2025` masuk ke chunk risiko | Evidence risiko kotor, bisa salah dipakai sebagai WHERE | Filter blok tanda tangan/penutup sebelum chunking | Rencana |
| 3 | Retrieval | Dulu evidence kurang dari 5 karena threshold | Model kekurangan konteks | Selalu Top-5 meski skor rendah, tanpa threshold | Selesai (v8) |
| 4 | Retrieval | WHERE tidak mendapat chunk Dasar Hukum Yogyakarta | WHERE bisa NOT_PASS keliru | Tambah bonus section Dasar Hukum/Gambaran Umum untuk WHERE, sesuai Panduan Pengecekan | Rencana |
| 5 | Retrieval | II.A.1 tidak mendapat SBPI dari acuan | Penilaian II.A.1 berbeda dengan manusia | Masukkan dokumen acuan (SBPI, 8 klaster PKPN) sebagai evidence pendukung II.A.1 | Rencana |
| 6 | Rubrik | Rubrik awal tidak mengikuti Panduan Pengecekan; acuan II.A.1 hanya Kepmen | Jawaban model tidak sesuai standar reviewer | Rubrik ditulis ulang per Panduan; acuan = isi folder acuan | Selesai |
| 7 | Output | 5W+1H dulu satu pertanyaan, status ada TIDAK_RELEVAN | Output sulit dinilai | Dipecah menjadi 8 pertanyaan, diringkas menjadi 3 output, status hanya PASS/NOT_PASS; RO tanpa lokasi fisik → WHERE PASS dengan alasan | Selesai |
| 8 | Inferensi | JSON model kadang rusak / tidak lolos verifier | Baris gagal diproses | `repair_answer` + `verify`; v7 lolos 10/11 | Sebagian (1 masih gagal) |
| 9 | Evaluasi | Model vs manusia hanya cocok 5/7 (beda di II.A.1 dan WHERE; WHAT tidak bisa dinilai) | Akurasi belum cukup | Perbaiki retrieval (no. 4–5), lalu fine-tune LoRA dengan dataset 200 dokumen | Rencana |
| 10 | S2 | Hasil tidak stabil: v7 semua NOT_MATCH, v5 K2 MATCH | S2 belum bisa dipercaya | Tambah contoh negatif/positif K1–K3 di dataset, review manusia untuk K1–K3 | Rencana |
| 11 | S2 | Aturan K4 (fallback) belum final; pemakaian referensi K1–K3 belum diputuskan | Label S2 bisa berubah | Putuskan bersama tim sebelum dataset dibuat | Perlu keputusan |
| 12 | Review manusia | Form review masih banyak nilai default; K1–K3 belum direview | Data evaluasi kurang | Isi form lengkap, wajibkan alasan untuk tiap penilaian | Rencana |
| 13 | Presidio | Data pribadi ada di TOR; NIP asli ditemukan di 98 dari 171 TOR "masked" | Risiko kebocoran data | NIP diganti `[NIP_n]`; Presidio + recognizer NIP/telepon/email/nama berkonteks setelah Top-K; uji 120 sampel palsu, recall 100% | Selesai (pipeline dataset) |
| 14 | Lingkungan | Notebook lama ikut terjalankan (v5 pertama memakai kode lama) | Hasil salah tafsir | Cek versi kode/output dir di sel pertama; upload ulang zip setiap versi | Selesai |
| 15 | Dataset | Sintetis ±18% dokumen train (29 dari 165); 9 dari 11 pertanyaan punya kelas minoritas <30% di train | Model cenderung PASS untuk 5W+1H dan NOT_MATCH untuk K1/K2 | Tambah sintetis negatif/positif (total >200, perlu persetujuan) atau bobot kelas saat training | Perlu keputusan |
| 16 | Dataset | Label dibuat model guru, bukan golden | Evaluasi bisa bias | 35 TOR val/test (±385 pertanyaan) direview manusia | Rencana |
| 17 | Infrastruktur | Kode terbaru belum di-commit; disk tersisa ±2 GB | Kode bisa hilang, OCR bisa gagal | Commit worktree; kosongkan disk sebelum menjalankan dataset | Rencana |
| 18 | Ekstraksi | ±13% baris jadwal `jadwal tidak terbaca` (sel hijau penuh, tanda `x`, header bulan di halaman sebelumnya) | WHEN bisa NOT_PASS padahal jadwal ada | Perbaiki 3 pola di `tor_extract.py`; audit G2 memastikan tidak ada bulan karangan | Rencana |

Tambahkan ringkasan di atas tabel: jumlah masalah per status (kartu angka) dan filter berdasarkan tahap/status.

## Tampilan
- Urutan halaman: Ringkasan, 3 pipeline (User Prompt, S1, S2), 14 tahap, Prompt per Query, Dataset Overview, Proposisi, Hasil Analisis, Masalah & Solusi. Navigasi lengket di atas.
- Bagian atas: diagram alur horizontal 14 tahap (SVG inline), tiap kotak bisa diklik untuk lompat ke tahapnya.
- Tiap tahap: kartu dengan tab **Input / Proses / Output / Contoh**.
- Warna status: PASS/MATCH hijau, NOT_PASS/NOT_MATCH merah, belum direview abu-abu.
- Mendukung mode gelap, lebar ponsel tanpa scroll horizontal (kotak kode boleh scroll sendiri).
- Bahasa Indonesia, kalimat pendek.

## Output
- `06-docs/llm-pipeline/pipeline-overview.html` (satu file).
- Di akhir, laporkan: tahap mana yang contohnya diambil dari file (sebut path-nya) dan mana yang ilustrasi.
