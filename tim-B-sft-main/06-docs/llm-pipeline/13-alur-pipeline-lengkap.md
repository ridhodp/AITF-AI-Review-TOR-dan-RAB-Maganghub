# Alur pipeline screening TOR, dari awal sampai akhir

Diperbarui 2026-11-12. Contoh memakai TOR `059.GK.7657.CAA.001` (Peralatan dan Fasilitas STMM 2026). Contoh yang ditandai "disederhanakan" dipotong supaya pendek; selain itu diambil dari file nyata.

## Ringkasan alur

```
[1] Sumber dokumen (PDF di Drive)
      |
[2] Ekstraksi TOR (JSON per TOR)            [2b] Checklist + acuan (JSON)
      |                                            |
      +--------------------+-----------------------+
                           |
[3] Retrieval tim retrieval (11 JSON per TOR: Top-5 + acuan)
                           |
[4] Adapter (1 case JSON per TOR per pertanyaan, + status evidence)
                           |          \__ EVIDENCE_NOT_RETRIEVED -> model dilewati
[5] Rapikan teks + masking (case JSON yang sama, teks sudah bersih)
                           |
[6] Susun prompt v8 (messages JSON: system + user)
                           |
          +----------------+----------------+
          |                                 |
     TRAINING                             DEPLOY
[T1] Model guru (teacher_raw.jsonl)    [D1] Qwen + adapter LoRA (teks JSON)
[T2] Verifier + review                 [D2] Repair + verifier (results.jsonl)
[T3] Dataset (train/val/test.jsonl)    [D3] Agregasi S1 + kategori S2
[T4] Latih LoRA (adapter .safetensors) [D4] Hasil per TOR (JSON)
[T5] Evaluasi test golden (metrics)    [D5] Review manusia (human_review.jsonl)
          |                                 ^
          +--- adapter terbaik dipakai -----+
```

## Lokasi file

| Apa | Lokal (worktree `llm-section-review-c565e2`) | Drive `AITF/` |
|---|---|---|
| PDF TOR, acuan, checklist | `01-source-data/` (repo utama) | `01-data/source/*.zip` |
| Hasil ekstraksi | `dataset/extracted/*.json` | belum |
| Input tim retrieval | `04-llm/experiments/retrieval_extracted/` | `01-data/corpus/topk.zip` (versi lama) |
| Kode pipeline | `04-llm/src/tor_*.py`, `retrieval_adapter.py` | `src/src.zip` |
| Dataset SFT | `dataset/v2/` | `01-data/sft/sft_v5.zip` |
| Notebook | `04-llm/notebooks/` | `02-notebooks/` |
| Adapter dan hasil | belum ada | `03-llm-progress/models`, `results` |
| Dokumentasi | `06-docs/llm-pipeline/` | `docs/` |

---

## Bagian 1. Sumber dokumen

- Apa: PDF TOR yang sudah dimasking pemilik data, dokumen acuan (Kepmen, SBPI, 8 klaster PKPN), dan Panduan Pengecekan.
- Format: PDF di dalam zip.
- Di Drive: `AITF/01-data/source/source_tor.zip` (15 MB), `source_reference.zip` (218 MB), `source_checklist.zip`, dan lainnya.
- Dipakai di Colab dengan mount:

```python
from google.colab import drive
drive.mount('/content/drive')
ROOT = '/content/drive/MyDrive/AITF'
```

Isi TOR sudah dimasking dari sumbernya, contohnya:
```text
Sekretaris
[MASKED SATKER]
[MASKED DATA-PEJABAT-12.06]
NIP.
```

## Bagian 2. Ekstraksi TOR

- Kode: `tor_extract.py` (pdfplumber), dijalankan di laptop saat membuat dataset.
- Input: satu PDF TOR.
- Proses: teks dibagi per bab; tabel jadwal berwarna diubah menjadi kalimat bulan; baris tabel menjadi kalimat; paragraf yang terpotong halaman disambung.
- Output: satu file JSON per TOR.

```json
{
 "document_id": "7657.CAA.001__2026__fc83ed54",
 "base_doc_id": "7657.CAA.001",
 "path": "01-source-data/tor/masked/1 Oktober 2025/059.GK.7657.CAA.001 ... 2026.pdf",
 "sections": [
  {"bagian": "1. Dasar Hukum", "halaman": [2],
   "teks": "1. Dasar Hukum\nSesuai dengan amanat Peraturan Presiden Nomor 33 Tahun 2014 tentang Pendirian Sekolah Tinggi Multi Media ...",
   "jenis": ["text"]},
  {"bagian": "G. Timeline", "halaman": [6],
   "teks": "G. Timeline\nJadwal pelaksanaan 2026.\nPenetapan Spesifikasi Teknis Barang: Januari.\nPengadaan Barang melalui e-purchasing dan proses Negosiasi: Februari.\nPelaksanaan Kontrak dan Pengiriman Barang: Maret sampai November.\nSerah Terima Barang: Mei sampai Desember.",
   "jenis": ["schedule"]}
 ]
}
```
(disederhanakan: daftar `sections` dipotong)

## Bagian 2b. Checklist dan acuan

- Isi: 8 pertanyaan S1 (II.A.1, WHAT, WHY, WHO, WHEN, WHERE, HOW, II.B.2) dan 3 pertanyaan S2 (K1, K2, K3), masing-masing dengan rubrik dari Panduan Pengecekan. Daftar lengkap ada di `12-riwayat-prompt.md`.
- Acuan: definisi kategori dari Kepmen untuk S2; PKPN dan SBPI untuk II.A.1.

## Bagian 3. Retrieval (tim retrieval)

- Siapa: tim retrieval. Chunk TOR dipakai sebagai query, dicocokkan ke dokumen acuan, lalu diberi peringkat. Tim LLM hanya memakai hasilnya.
- Output: `input.zip`, 11 file JSON per TOR (satu per pertanyaan). Selalu 5 chunk walaupun skornya rendah.

```json
{
 "tor": "059.GK.7657.CAA.001 TOR.json",
 "checklist": {"id": "GEN-II.B.1-WHEN", "teks": "Apakah TOR menjelaskan kapan RO dilaksanakan?"},
 "pengaturan": {"pencarian": {"mode": "section_map", "top_k": 5, "peringkat": "bm25+bonus_section"},
                "ekstraksi": "tor_extract"},
 "hasil_per_chunk_tor": [
  {"query_id": "II.B.1-WHEN",
   "query": "Apakah TOR menjelaskan kapan RO dilaksanakan?",
   "section": {"judul": "D. Strategi Pencapaian Keluaran (Output)", "skor": 20.0443, "peringkat_chunk": 1},
   "chunk_tor": [{"id": "chunk#1", "ukuran": 85, "pages": [4],
                  "text": "a) Metode Pelaksanaan\nPelaksanaan pengadaan peralatan pendukung praktik mahasiswa ...",
                  "top_k": [], "top_k_sebelum_rerank": []}]},
  {"query_id": "II.B.1-WHEN",
   "section": {"judul": "J. Manajemen Risiko", "skor": 14.9244, "peringkat_chunk": 2},
   "chunk_tor": ["..."]}
 ]
}
```
(disederhanakan: peringkat 3-5 dipotong. Untuk II.A.1 dan S2, `top_k` di chunk pertama berisi potongan acuan.)

## Bagian 4. Adapter

- Kode: `retrieval_adapter.build_case()`.
- Input: satu file JSON dari bagian 3.
- Proses: chunk TOR menjadi `TOR1`-`TOR5`, potongan acuan menjadi `REF1`, `REF2`, dan seterusnya. Setiap kasus diberi status evidence.
- Output: satu case per TOR per pertanyaan.

```json
{
 "review_id": "059.GK.7657.CAA.001",
 "criterion": {"id": "GEN-II.B.1-WHEN",
               "question": "Apakah TOR menjelaskan kapan RO dilaksanakan?",
               "rubric": "PASS bila Strategi Pencapaian Keluaran (tahapan dan waktu pelaksanaan) atau Kurun Waktu Pencapaian Keluaran menyebut waktu."},
 "evidence": [
  {"evidence_id": "TOR1", "role": "TOR", "source": "D. Strategi Pencapaian Keluaran (Output)", "pages": [4], "text": "a) Metode Pelaksanaan ..."},
  {"evidence_id": "TOR3", "role": "TOR", "source": "G. Timeline", "pages": [6], "text": "Jadwal pelaksanaan 2026. ..."}
 ],
 "metadata": {"evidence_status": "OK"}
}
```
(disederhanakan)

| `evidence_status` | Arti | Lanjut |
|---|---|---|
| `OK` | Evidence lengkap | Bagian 5 |
| `PARTIAL` | Ada bab penting yang tidak terambil | Bagian 5 |
| `EVIDENCE_NOT_RETRIEVED` | Tidak ada evidence | Model tidak dipanggil, hasil dicatat tanpa status |

## Bagian 5. Rapikan teks dan masking

| Langkah | Status |
|---|---|
| Tabel jadwal berwarna menjadi kalimat bulan | Sudah, di ekstraksi (bagian 2). Perlu dipastikan tim retrieval memakai hasil ini |
| Buang footer tanda tangan elektronik (`clean_evidence_text`) | Sudah |
| Rapikan placeholder yang terpecah (`[MASKED DAT A]` menjadi `[MASKED DATA]`) | Belum |
| Masking NIP, email, telepon, nama yang lolos dari masking sumber (Presidio, `pii_mask.py`) | Sudah di pembuatan dataset; belum di jalur deploy |

Contoh:
```text
Sebelum: ... Yogyakarta, Juni 2025 Catatan : - UU ITE No 11 Tahun 2008 Pasal 5 ayat 1 ... BSrE [MASKED DATA]
         NIP. 199001012020011001
Sesudah: ... Yogyakarta, Juni 2025
         NIP. [NIP_1]
```

## Bagian 6. Susun prompt v8

- Kode: `build_messages()` di `tor_experiment.py`.
- Output: daftar pesan chat (JSON). Dua peran: `system` (aturan tetap) dan `user` (isi per kasus).

```json
[
 {"role": "system", "content": "Anda asisten reviu TOR pemerintah. Nilai satu kriteria hanya berdasarkan evidence.\nJawab satu objek JSON berbahasa Indonesia tanpa teks lain, dengan urutan kunci bukti, reasoning, status, recommendation.\nbukti: 1-3 temuan {\"evidence_id\":\"TOR1\",\"bagian\":\"judul bagian evidence\",\"isi\":\"ringkasan isi evidence yang relevan\"}.\nAngka, tanggal, bulan, dan tahun di isi harus sama dengan evidence. Jangan menambahkan informasi yang tidak ada di evidence.\nBila tidak ada bukti yang memenuhi rubrik, isi bukti dengan bagian yang kurang atau [], lalu jelaskan di reasoning.\nreasoning: hubungkan bukti dengan rubrik. Jelaskan isi TOR, bukan proses penilaian.\nstatus: PASS atau NOT_PASS. Teks yang hanya berkaitan secara umum belum memenuhi kriteria. PASS wajib punya bukti TOR.\nrecommendation: perbaikan konkret untuk TOR ini dan bagian yang perlu ditambah atau diubah. Bila PASS, isi \"-\".\nBentuk jawaban: {\"bukti\":[...],\"reasoning\":\"...\",\"status\":\"PASS atau NOT_PASS\",\"recommendation\":\"...\"}"},
 {"role": "user", "content": "REVIEW 059.GK.7657.CAA.001\n\nKRITERIA GEN-II.B.1-WHEN: Apakah TOR menjelaskan kapan RO dilaksanakan?\nRUBRIK: PASS bila Strategi Pencapaian Keluaran (tahapan dan waktu pelaksanaan) atau Kurun Waktu Pencapaian Keluaran menyebut waktu.\n\nEVIDENCE:\n\n<evidence id=\"TOR1\" sumber=\"D. Strategi Pencapaian Keluaran (Output)\">\na) Metode Pelaksanaan ...\n</evidence>\n\n<evidence id=\"TOR3\" sumber=\"G. Timeline\">\nJadwal pelaksanaan 2026. ...\n</evidence>\n\nJawab JSON saja."}
]
```
(disederhanakan: evidence dipotong)

Panjang input: median sekitar 1.950 token; II.A.1 dan S2 lebih panjang (4.000-5.600 token) karena acuan. `max_length` latih yang disarankan 6.144.

---

## Jalur training

### T1. Model guru
- Kode: `dataset/scripts/teacher.py` (laptop, lewat 9Router).
- Input: pesan dari bagian 6.
- Output: `teacher_raw.jsonl`, satu baris per pertanyaan.

```json
{"id": "059.GK.7657.CAA.001::GEN-II.B.1-WHEN", "model": "ag/claude-sonnet-5-5", "attempts": 1,
 "answer": {"bukti": [{"evidence_id": "TOR3", "bagian": "G. Timeline", "isi": "Spesifikasi Januari, pengadaan Februari, kontrak dan pengiriman Maret sampai November 2026"}],
            "reasoning": "Bagian Timeline menyebut waktu tiap tahap pelaksanaan, sesuai rubrik WHEN.",
            "status": "PASS", "recommendation": "-"},
 "log": []}
```
(contoh format v8. Dataset sft_v5 yang ada sekarang masih memakai format v7.)

### T2. Verifier dan review
- Kode: `verify()` dan `repair_answer()`.
- Jawaban ditolak bila: `evidence_id` tidak ada, `bagian` tidak cocok, angka/bulan/tahun di `isi` tidak ada di evidence, PASS/MATCH tanpa bukti TOR, NOT_PASS tanpa rekomendasi, atau bukti S2 dari REF. Jawaban yang ditolak dikirim balik ke guru.
- Val dan test dicek manusia supaya menjadi label golden.

### T3. Dataset dan split
- Kode: `assemble.py` / `assemble_v2.py`, validator.
- Output: `tor_screening.v2.jsonl` (dengan metadata) dan `train.jsonl`, `val.jsonl`, `test.jsonl` (hanya `messages`).
- Split per dokumen: val 15 TOR asli, test 20 TOR asli, sisanya train (asli + sintetis).
- Di Drive: `AITF/01-data/sft/sft_v5.zip` (400 TOR, 4.400 baris: train 4.015, val 165, test 220).

Satu baris `train.jsonl`:
```json
{"messages": [
  {"role": "system", "content": "Anda asisten reviu TOR pemerintah. ..."},
  {"role": "user", "content": "REVIEW 4485.AEC.001__2026__8d8800a6\n\nKRITERIA GEN-II.A.1: ..."},
  {"role": "assistant", "content": "{\"bukti\": [...], \"reasoning\": \"...\", \"status\": \"NOT_PASS\", \"recommendation\": \"...\"}"}
]}
```

### T4. Latih LoRA
- Tempat: notebook `AITF_LLM_vN` di Colab L4.
- Input: `train.jsonl` dan `val.jsonl`.
- Konfigurasi awal: LoRA r=16, semua lapisan linear (q, k, v, o, gate, up, down), bf16, batch 1 dengan gradient accumulation 16, loss hanya pada jawaban `assistant`.
- Output: folder adapter di `AITF/03-llm-progress/models/<nama-eksperimen>/`:
```
adapter_config.json
adapter_model.safetensors   (sekitar 60-80 MB untuk model 3-4B)
tokenizer files
metrics.json
```

### T5. Evaluasi test golden
- Input: `test.jsonl` (20 TOR asli yang sudah direview).
- Dibandingkan: baseline tanpa LoRA dan dengan LoRA.
- Output: `metrics.json` per eksperimen dan tabel `results.csv`.
```json
{"run": "e1_qwen3-4b_lora", "screening1": {"macro_f1": 0.0, "accuracy": 0.0},
 "screening2": {"macro_f1": 0.0}, "verifier_pass_rate": 0.0, "vram_peak_gb": 0.0}
```
(bentuk saja; angka belum ada)

---

## Jalur deploy

### D1. Inferensi
- Model: Qwen dimuat bersama adapter LoRA dari Drive.
- Input: pesan dari bagian 6, 11 per TOR.
- Output: teks yang seharusnya JSON, dengan bentuk sama seperti jawaban di T1.

### D2. Repair dan verifier
- Kode: `run_one()`; bila gagal, satu kali retry dengan catatan kesalahan.
- Output: `results.jsonl`, satu baris per pertanyaan.
```json
{"experiment": "topk_tor", "review_id": "059.GK.7657.CAA.001", "item": "GEN-II.B.1-WHEN", "screening": "S1",
 "technical_status": "OK", "status": "PASS", "raw_status": "PASS", "long_bukti": 0,
 "final_answer": {"bukti": ["..."], "reasoning": "...", "status": "PASS", "recommendation": "-"},
 "first_pass": true, "oom": false, "total_latency_s": 8.4, "input_tokens": 1701,
 "attempts": [{"attempt": 1, "raw_output": "...", "repairs": 0, "errors": []}]}
```
(disederhanakan)

`technical_status`: `OK`, `VERIFICATION_FAILED`, `PARSE_FAILED`, `INPUT_TOO_LONG`, `MODEL_ERROR`, `EVIDENCE_NOT_RETRIEVED`.

### D3. Agregasi
- Kode: `final_rows()` dan `_category()`.
- S1: 8 jawaban menjadi 3 output. GEN-II.B.1 PASS hanya bila keenam aspek PASS. RO tanpa lokasi fisik dinilai WHERE PASS dengan alasan.
- S2: kategori dari K1-K3; bila semuanya NOT_MATCH, K4 (fallback, belum final).
```json
{"review_id": "059.GK.7657.CAA.001", "item": "GEN-II.B.1", "screening": "S1", "status": "NOT_PASS",
 "raw_status": "NOT_PASS", "failed_aspects": []}
```

### D4. Hasil per TOR
```json
{"tor": "059.GK.7657.CAA.001",
 "screening_1": {"GEN-II.A.1": "NOT_PASS", "GEN-II.B.1": "NOT_PASS", "GEN-II.B.2": "PASS"},
 "screening_2": {"kategori": 3},
 "detail": [{"item": "GEN-II.B.1-WHERE", "status": "NOT_PASS", "bukti": ["..."], "reasoning": "...", "recommendation": "..."}]}
```
(bentuk usulan; belum ada fungsi yang menulis file gabungan ini)

### D5. Review manusia
- Tempat: cell form review di notebook.
- Output: `human_review.jsonl`.
```json
{"review_id": "059.GK.7657.CAA.001", "item": "GEN-II.B.1-WHERE", "reviewer": "Radis", "human_status": "PASS",
 "evidence_sufficient": "TIDAK", "citations_ok": "TIDAK", "note": "Lokasi STMM Yogyakarta ada di Dasar Hukum"}
```
Koreksi reviewer bisa menjadi data latih berikutnya di T3. Usulan tambahan kolom (rekomendasi berguna) ada di BRAINSTORM topik 5.

---

## Yang belum selesai

1. Normalisasi placeholder (`[MASKED DAT A]`).
2. Masking Presidio di jalur deploy.
3. Dataset dijawab ulang dengan format v8 (sft_v6).
4. Review manusia untuk 35 TOR val/test.
5. Notebook `AITF_LLM_v3` (satu notebook berisi prompt, verifier, training, evaluasi, review).
6. Fungsi penulis hasil per TOR (D4).
7. Kesepakatan dengan tim retrieval: konversi jadwal dan format input.
8. Prompt v8 belum diuji ke model.
