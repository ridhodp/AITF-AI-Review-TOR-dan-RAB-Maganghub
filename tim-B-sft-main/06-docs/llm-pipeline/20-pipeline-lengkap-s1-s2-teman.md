# Pipeline lengkap: Screening 1, Screening 2, dan LLM tim teman (usulan, 2026-11-19)

Status: **usulan Tim LLM (Radis)**. Angka token adalah target desain; dikunci setelah diukur dengan tokenizer Qwen pada 171 TOR asli.

Dasar: pipeline v9 (`17-rencana-hermes-v9.md`), format checklist retrieval (`18-format-checklist-retrieval.md`), kontrak output (`19-kontrak-output-llm.md`), diagram pipeline retrieval terbaru (II.A.1 lewat vector DB, II.B.1 dan II.B.2 lewat ekstraksi LLM).

## 1. Prinsip

1. **Satu sumber teks.** Semua jalur memakai hasil tim ekstraksi yang sama: `tor_id`, bagian TOR (judul + isi), tabel sebagai teks, token `[MASKED ...]`, dan kepala RO (Kegiatan, Rincian Output, Volume) dari Sampul.
2. **Chunking per pertanyaan.** Tiap pertanyaan punya cara chunking sendiri setelah ekstraksi. Ada dua tingkat:
   - *chunk cari* 128 token (overlap 30): untuk pencarian hybrid e5-base + BM25 dan vector DB acuan.
   - *jendela LLM* ≤2.000 token: gabungan chunk berurutan dari bagian yang sama, yang benar-benar dikirim ke LLM. Baris tabel tidak boleh terpotong.
3. **Jumlah panggilan API tetap per pertanyaan** (lihat bagian 6). Bila bahan lebih panjang dari jatah, bahan dipotong menurut peringkat, bukan menambah panggilan. Potongan dicatat (`terpotong: true`).
4. **Batas token per panggilan.** Semua panggilan tim kita ≤4.096 token (input + output), sehingga model 7-8B dengan LoRA muat untuk latih dan inferensi di L40 48 GB.
5. **Vector DB hanya untuk dokumen acuan** (II.A.1 dan Screening 2). Teks TOR dicari dengan hybrid per TOR, tidak disimpan permanen.
6. **Output sama, input boleh beda.** Tim kita dan tim teman memakai input dan model sendiri; keduanya keluar lewat normalizer ke kontrak dokumen 19.

## 2. Alur keseluruhan

```
TOR PDF
 └─ Tim ekstraksi: tor_id, bagian, tabel, masking, kepala RO
     ├─ Tim kita, Screening 1 (kualitas)
     │   ├─ II.A.1  chunking → vector DB acuan → 1 call penilai
     │   ├─ II.B.1  6 unsur × (pemetaan bagian → jendela → ≤2 call ekstraktor → 1 call perangkum) → agregat 6/6
     │   └─ II.B.2  chunking bagian risiko → 1 call penilai
     ├─ Tim kita, Screening 2 (kategori)
     │   └─ K1 → K2 → K3 → K4: chunking TOR + vector DB Kepmen → 1 call per K, berhenti di MATCH pertama
     └─ Tim teman, Screening 1 (kelengkapan)
         └─ 6 kelompok bagian utuh → 1 call per kelompok
 → verifier (tim kita) → normalizer tiap tim → validasi JSON Schema → gabung per TOR → backend → frontend
```

Ketiga jalur berjalan paralel per TOR. Satu jalur gagal tidak menghentikan jalur lain; butirnya ditandai `error`.

## 3. Screening 1 tim kita

### 3.1 II.A.1 Keterkaitan dengan PN/RPJMN/RKP/PKPN/Renstra/Direktif

| Langkah | Isi |
|---|---|
| 1. Pilih bagian TOR | Sampul, Dasar Hukum, Gambaran Umum/Latar Belakang, KPI (SECTION_MAP `GEN-II.A.1`) |
| 2. Chunking | Bagian dipotong *chunk cari* 128 token |
| 3. Vector DB acuan | Tiap chunk TOR jadi query ke koleksi `doc_acuan` (e5-base, prefix `query:`/`passage:`), filter dokumen = PKPN, PN 2027, direktif Presiden/Menteri, Renstra. Hybrid dense 20 + BM25 20, RRF k=60 → pool 20 → reranker bge-reranker-v2-m3 → top 3 acuan |
| 4. Susun input | Evidence TOR ≤1.500 token (chunk TOR dengan skor acuan tertinggi, disambung per bagian) + acuan ≤1.200 token |
| 5. LLM | **1 call** penilai → PASS / NOT_PASS + bukti |
| 6. Verifier | Bukti PASS harus dari TOR; acuan hanya pembanding |

Catatan: file checklist retrieval sekarang hanya mengirim chunk Sampul dan acuan Renstra (`18-format-checklist-retrieval.md` §5 poin 3). Langkah 1 dan filter dokumen di langkah 3 adalah usulan ke tim retrieval.

### 3.2 II.B.1 Rincian Output 5W+1H

Satu pertanyaan II.B.1 dipecah menjadi **6 sub-pertanyaan**, masing-masing dengan pemetaan bagian sendiri:

| Sub-pertanyaan | Ditanyakan | Bagian TOR yang dipetakan | Query retrieval sekarang |
|---|---|---|---|
| II.B.1-WHAT | Apa Rincian Output dan volumenya | Sampul (RO, volume), Gambaran Umum, Ruang Lingkup/Coverage | latar belakang, gambaran umum |
| II.B.1-WHY | Mengapa RO dibutuhkan | Dasar Hukum, Gambaran Umum/Latar Belakang | latar belakang, gambaran umum |
| II.B.1-WHO | Siapa penerima manfaat / pelaksana | Penerima Manfaat (Beneficiary) | penerima manfaat |
| II.B.1-WHEN | Kapan dilaksanakan | Timeline/Workplan/Kurun Waktu/Tahapan dan Waktu (termasuk tabel jadwal), Strategi Pencapaian | timeline, strategi pencapaian, tahapan dan waktu, kurun waktu |
| II.B.1-WHERE | Di mana dilaksanakan | Sampul (lokasi)\*, Gambaran Umum, Strategi/Metode Pelaksanaan, Ruang Lingkup | tempat/lokasi pelaksanaan, strategi, metode |
| II.B.1-HOW | Bagaimana dilaksanakan | Strategi Pencapaian/Metode Pelaksanaan, Tahapan | strategi, metode, tahapan dan waktu |

\* Sampul untuk WHERE belum ada di SECTION_MAP; ditambahkan karena pada CAA.001 lokasi hanya ada di Sampul/Ruang Lingkup (dokumen 18 §3).

Alur tiap unsur:

| Langkah | Isi |
|---|---|
| 1. Pemetaan bagian | Cocokkan judul bagian dengan pola SECTION_MAP unsur itu. Bila tidak ada yang cocok → fallback hybrid/BM25 Top-5 chunk 128 token dengan query unsur |
| 2. Chunking | Bagian yang cocok disambung lalu dipotong menjadi *jendela* ≤2.000 token, tanpa memotong baris tabel |
| 3. Pilih jendela | Bila lebih dari 2 jendela, ambil 2 dengan skor BM25 tertinggi terhadap query unsur |
| 4. Ekstraktor | **≤2 call** (1 per jendela) → kandidat bukti {bagian, kutipan} untuk unsur itu |
| 5. Perangkum | **1 call** → meranking kandidat (≤1.200 token) → status, reasoning, rekomendasi, bukti terpilih |
| 6. Verifier | Kutipan harus ada di teks jendela |

Agregat oleh kode: II.B.1 PASS hanya bila 6/6 unsur PASS. Jumlah call: 12-18 per TOR (6 perangkum + 6-12 ekstraktor).

### 3.3 II.B.2 Manajemen risiko

| Langkah | Isi |
|---|---|
| 1. Pilih bagian | Manajemen Risiko (SECTION_MAP `manajemen ris`), termasuk tabel risiko |
| 2. Chunking | Bagian utuh bila ≤2.000 token. Bila lebih, tabel dipotong per baris dan diambil baris dengan skor tertinggi untuk query "identifikasi risiko, penyebab, dampak, mitigasi" sampai 2.000 token. Bagian tidak ditemukan → fallback hybrid Top-5 |
| 3. LLM | **1 call** penilai → PASS bila ada identifikasi risiko dan mitigasinya |
| 4. Verifier | Seperti II.A.1, tanpa acuan |

## 4. Screening 2 tim kita (kategori RO)

| Langkah | Isi |
|---|---|
| 1. Pilih bagian TOR per K | K1: Sampul, Dasar Hukum, Ruang Lingkup, Biaya. K2: Sampul, Dasar Hukum, Gambaran Umum, KPI, Biaya. K3: Sampul, Gambaran Umum, Ruang Lingkup, KPI. K4: sama dengan K3 (SECTION_MAP `KAT-K*`; K4 usulan) |
| 2. Chunking | *Chunk cari* 128 token; hybrid dengan query rubrik K → Top-5 → disambung per bagian, evidence TOR ≤1.500 token |
| 3. Vector DB acuan | Query = rubrik K + 2 chunk TOR teratas, ke koleksi `doc_acuan` dengan filter dokumen = Kepmen kategori RO (pasal definisi dan contoh kategori). Pool 20 → reranker → top 3, ≤1.000 token |
| 4. LLM | **1 call per K**: MATCH / NOT_MATCH. Berurutan K1 → K2 → K3 → K4, berhenti di MATCH pertama |
| 5. Hasil | Kategori = K pertama yang MATCH. Bila K4 juga NOT_MATCH → K4 dengan tanda `perlu_cek` (aturan fallback belum final) |
| 6. Verifier | Bukti MATCH harus dari TOR, bukan dari Kepmen |

Definisi singkat tiap kategori tetap ditulis di rubrik prompt (statis). Vector DB dipakai untuk pasal dan contoh pendukung dari Kepmen. Jumlah call: 1-4 per TOR.

File checklist S2 dari tim retrieval belum ada; format diusulkan sama dengan checklist S1 (`18` §5 poin 4), ditambah blok acuan Kepmen.

## 5. Tim teman: Screening 1 kelengkapan (dari `kelompok_out`)

| Langkah | Isi |
|---|---|
| 1. Pilih bagian | Bagian TOR utuh dari ekstraksi, tanpa retrieval dan tanpa vector DB |
| 2. Kelompok | Latar Belakang → I.M.1, I.M.2, I.M.3; Penerima Manfaat → I.N.1; Strategi → I.O.1, I.O.2, I.O.3; Kurun Waktu → I.P; Biaya → I.Q; Manajemen Risiko → I.R |
| 3. Prompt | Kepala RO + "Butir dinilai" + isi bagian |
| 4. LLM | **1 call per kelompok**, 6 per TOR → `{kode: {logis, alasan, saran}}` |
| 5. Normalizer | `I.P` → `I.P.1` dst.; kutipan '...' di `alasan` → `bukti`; I.M.2-3 dan I.O.2-3 jadi `sub` |

Panjang prompt di data mereka: median 914, maks 4.629 token. Yang belum diketahui dan perlu dikonfirmasi: cara memilih bagian bila judul bab tidak baku, perlakuan bila bagian tidak ada, dan model dasar yang dipakai.

## 6. Jatah panggilan dan token per TOR

| Pertanyaan | Jenis call | Call per TOR | Evidence TOR | Acuan | Total maks per call\* |
|---|---|---|---|---|---|
| II.A.1 | Penilai | 1 | ≤1.500 | ≤1.200 | ≈3.900 |
| II.B.1 (6 unsur) | Ekstraktor | 6-12 | ≤2.000 | - | ≈3.000 |
| II.B.1 (6 unsur) | Perangkum | 6 | kandidat ≤1.200 | - | ≈2.300 |
| II.B.2 | Penilai | 1 | ≤2.000 | - | ≈3.100 |
| K1-K4 | Penilai | 1-4 | ≤1.500 | ≤1.000 | ≈3.700 |
| **Tim kita** | | **15-24** | | | **≤4.096** |
| Tim teman | Penilai kelogisan | 6 | bagian utuh | - | maks 4.629 (data mereka) |

\* sistem + rubrik ≈500-700, kepala RO ≈100, output ≈400 token.

Akibat untuk L40 48 GB:
- Latih LoRA tim kita dengan `max_length` 4.096. Model 7-8B bf16 (≈16 GB bobot) + LoRA + gradient checkpointing muat.
- Inferensi: satu server (mis. vLLM, OpenAI-compatible) dengan `max_model_len` 6.144 supaya prompt terpanjang tim teman juga muat. Bila model dasar kedua tim sama, satu model dasar melayani dua adapter LoRA (tim kita, tim teman). Bila beda, dua proses berbagi memori GPU.
- Call dalam satu TOR dikirim paralel kecuali K1-K4 (berurutan) dan perangkum (menunggu ekstraktornya).

## 7. Kunci API dan pemanggilan

- Model tim kita dan tim teman dilayani sebagai API internal. Kunci API disimpan di Secrets/variabel lingkungan server (mis. `LLM_API_KEY`), tidak ditulis di kode, notebook, prompt, maupun log.
- Hanya orkestrator yang memegang kunci. Backend memanggil orkestrator, bukan model langsung.
- Tiap call mencatat `tor_id`, `kode`, `model`, `versi_prompt`, jumlah token masuk/keluar, dan durasi (untuk audit dan memantau jatah token).
- Call gagal (timeout, JSON rusak, ditolak verifier) diulang maksimal 1 kali; bila tetap gagal, butir ditandai `error`, bukan `lolos: false`.
- Guru untuk dataset (Gemini lewat 9Router) memakai `teacher.api_key()` seperti sekarang dan tidak dipakai saat produksi.

## 8. Keputusan yang perlu disepakati

1. Batas 4.096 token per call tim kita dan jatah 2 jendela per unsur II.B.1.
2. Perangkum tetap dipanggil walau hanya ada 1 jendela (usulan: ya, supaya bentuk data latih seragam).
3. Koleksi vector DB untuk Kepmen kategori RO: dibuat tim retrieval di `doc_acuan` atau koleksi baru.
4. Aturan bila K1-K4 semuanya NOT_MATCH.
5. Model dasar bersama dengan tim teman (satu server dua adapter, atau dua server).
