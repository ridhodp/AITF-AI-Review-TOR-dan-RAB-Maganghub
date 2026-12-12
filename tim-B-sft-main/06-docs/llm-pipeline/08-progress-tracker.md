# Progress Tracker — Tim LLM

Terakhir diperbarui: 2026-10-26

Update file ini setiap ada perubahan status. Detail teknis pipeline ada di
`07-pipeline-end-to-end.md`.

Status: `DONE` · `IN PROGRESS` · `TODO` · `BLOCKED` · `NEEDS AGREEMENT`

## 1. Ringkasan

| Area | Status | Catatan |
|---|---|---|
| Reorganisasi workspace | DONE | `01-source-data` → `06-docs` + `archive`, hash terverifikasi |
| Modul `04-llm/src` | DONE | config, schemas, adapter, prompts, model, screening, envelope, corpus |
| Kontrak JSON | DONE | `llm-input.v1`, `screening2-output.v1` + contoh |
| Test suite | DONE | 68 test lulus |
| Notebook tipis | DONE | `demo_screening.ipynb` (generator `kaggle/build_notebook.py`) |
| Notebook Kaggle mandiri | DONE | modul `src/` inline |
| Korpus demo + dataset Kaggle | DONE | `raissamarva/aitf-screening-corpus`, 10.014 chunk |
| Checklist dari XLSX | DONE | 6 kriteria S1, 12 pertanyaan S2 |
| Run Kaggle (data nyata, dummy model) | DONE | kernel v5 COMPLETE |
| Notebook E2E | DONE | `aitf_e2e_screening.ipynb` (generator `kaggle/build_e2e_notebook.py`), payload `review_envelope.json` |
| Run Kaggle (Qwen asli) | DONE | `aitf-e2e-screening` v3, GPU T4, tanpa `HF_TOKEN` (model publik) |
| Evaluasi kualitas Qwen | IN PROGRESS | v3 8/18 gagal verifier; v5 (Top-K) 1/6 |
| Integrasi Top-K tim retrieval | DONE (file) | `src/topk.py`, data `04-llm/data/topk/` dari `sft.zip` |
| Tracking repo org GitHub | DONE (read-only) | `07-upstream/` + `sync.sh`; akun tidak punya akses push |
| Integrasi Top-K API | BLOCKED | endpoint belum ada |
| Integrasi PostgreSQL | BLOCKED | belum ada skema/akses |

## 2. Riwayat run

| Tanggal | Kernel | Data | Model | Hasil |
|---|---|---|---|---|
| 2026-10-23 | v1 | dummy | dummy | ERROR — `src/` tidak terbawa |
| 2026-10-23 | v2 | dummy | dummy | ERROR — `Citation` tidak JSON serializable |
| 2026-10-23 | v3 | dummy | dummy | COMPLETE — S1 4 PASS / 2 VERIFICATION_FAILED; S2 kategori 1 |
| 2026-10-23 | v4 | nyata | dummy | COMPLETE — semua VERIFICATION_FAILED (dummy kutip ID palsu `TOR1`) |
| 2026-10-23 | v5 | nyata | dummy (evidence-aware) | COMPLETE — S1 1 PASS / 5 INSUFFICIENT; S2 kategori 1 |
| 2026-10-26 | e2e v1–v2 | nyata | Qwen | CANCEL — `kaggle kernels push --timeout 300` membatasi runtime 300 dtk |
| 2026-10-26 | e2e v3 | nyata | Qwen2.5-3B fp16 + e5-small | COMPLETE — lihat di bawah |
| 2026-10-27 | e2e v4 | Top-K `sft.zip` | Qwen2.5-3B fp16 | COMPLETE — 5/7 gagal verifier (kutipan >40 kata) |
| 2026-10-27 | e2e v5 | Top-K `sft.zip` | Qwen2.5-3B fp16 | COMPLETE — 1/6 gagal; S2 kategori 2 |
| 2026-10-28 | e2e v6 | korpus v2 (acuan update Okt) + e5-small | Qwen2.5-3B fp16 | COMPLETE — GT Recall@5 0.04; S1 4/6 gagal (1 OOM, prompt 7.7k token); S2 kategori 0 |
| 2026-10-28 | e2e v11 | notebook tunggal, input hanya `sft.zip` (kriteria `GEN-*`/`KAT-K*` apa adanya), S1 wajib kutip TOR saja | Qwen2.5-3B fp16 | COMPLETE — S1 GEN-II.B.1 NOT_PASS, GEN-II.B.2 NOT_PASS (keliru: TOR punya tabel risiko), GEN-II.A.1 gagal `QUOTE_NOT_IN_EVIDENCE`; S2 K1–K3 NO_MATCH → K4 |
| 2026-10-29 | e2e v12 | 2 reviu (CAA.001 `sft.zip` + AEC.001 stand-in RAB), prompt S2 netral, sel evaluasi | Qwen2.5-3B fp16 | COMPLETE — lolos verifier CAA 3/4, AEC 6/7; jawaban pertama lolos 2/4 dan 4/7; S2 K1 MATCH di keduanya; cek aplikasi FAIL 2/2 tidak di-PASS; GEN-II.B.2 CAA gagal verifier (label manual 0/1); GEN-IV.A.1 AEC gagal `QUOTE_NOT_IN_EVIDENCE` |
| 2026-10-28 | e2e v10 | notebook tunggal, Top-K `sft.zip`, S2 baru (K1–K3 ditanya, K4 fallback, klaim Satker, MATCH wajib kutip TOR) | Qwen2.5-3B fp16 | COMPLETE — S1 sama v9; S2 K1 MATCH dengan kutipan TOR1 (Perpres 33/2014) |
| 2026-10-28 | e2e v8 | notebook tunggal `aitf_llm_screening.ipynb`, korpus v2 + BM25 | Qwen2.5-3B fp16 | COMPLETE — S1 1 PASS, 1 NOT_PASS, 2 INSUFFICIENT, 2 gagal verifier; S2 kategori 2 (C05, C09 MATCH) |
| 2026-10-28 | e2e v9 | notebook tunggal, Top-K `sft.zip` | Qwen2.5-3B fp16 | COMPLETE — S1 1 INSUFFICIENT, 2 gagal (`MISSING_GROUNDED_REFERENCE`); S2 KAT-K1 MATCH (kutipan hanya dari acuan) |
| 2026-10-28 | e2e v7 | korpus v2 + BM25 + window 1200/budget 9000 | Qwen2.5-3B fp16 | COMPLETE — GT Recall@5 0.24; S1 2 NOT_PASS, 4 gagal verifier (tanpa OOM); S2 kategori 1 (C02 MATCH) |

Kernel demo: <https://www.kaggle.com/code/raissamarva/aitf-demo-screening-dummy>
Kernel E2E: <https://www.kaggle.com/code/raissamarva/aitf-e2e-screening>

### Hasil E2E v3 (Qwen asli)

Waktu: load 40 dtk, retrieval e5 83 dtk, S1 451 dtk, S2 232 dtk. 20 panggilan model, 4 retry,
prompt 2.6k–7.7k token. Pemeriksaan kontrak payload: PASS.

| Kriteria | Status | Technical | Catatan |
|---|---|---|---|
| II.A.1 | — | VERIFICATION_FAILED | `PARSE_FAILED` dua kali; output ±1.800 char, kemungkinan terpotong `max_new_tokens=650` |
| II.C.1 | INSUFFICIENT_EVIDENCE | — | 4 kutipan, `confidence=0.0` |
| II.C.2 | NOT_PASS | — | risiko ada, mitigasi tidak; 2 kutipan |
| IV.A.1 | — | VERIFICATION_FAILED | kutipan tidak persis, TOR tidak dikutip |
| IV.B.1 | — | VERIFICATION_FAILED | `MODEL_ERROR` (exception saat generate) |
| IV.C.1 | — | VERIFICATION_FAILED | kutipan tidak persis, REFERENCE tidak dikutip |

Screening 2: kategori 0 (reviu manual), tidak ada MATCH. 4 pertanyaan `VERIFICATION_FAILED`
(`C04`, `C07`, `C09`, `C11`: kutipan tidak persis / terlalu panjang), 3 `INSUFFICIENT`, 5 `NO_MATCH`.
Aturan "tidak fallback ke K4 saat ada INSUFFICIENT" bekerja.

### Integrasi Top-K tim retrieval (`sft.zip`, 2026-10-27)

Sumber: 4 file JSON di `04-llm/data/topk/` (TOR `059.GK.7657.CAA.001` Peralatan dan Fasilitas,
BM25 typed_256; acuan draft Kepmen v3, Docling + hybrid RRF e5-base; top 5 per channel).
Adapter `src/topk.py` memutar ulang hit apa adanya. Notebook E2E default `RETRIEVAL_SOURCE='topk'`.

Pemetaan ID: `II.A.1`→`GEN-II.A.1`, `II.C.1`→`GEN-II.B.1`, `II.C.2`→`GEN-II.B.2` (dicocokkan dari teks
pertanyaan; tim retrieval memakai penomoran lain). Screening 2 = 4 kategori `KAT-K1..K4`
(sheet `Screening 2 baru`, sesuai PRD K-20). Tidak ada channel RAB, jadi `IV.*` belum bisa dijalankan.

Perbaikan pipeline: `max_new_tokens` 650→1024, prompt kutipan 8–25 kata + wajib Bahasa Indonesia,
kutipan >40 kata dipotong ke 40 kata pertama (tetap verbatim, ditandai `trimmed`), alasan
`MODEL_ERROR`/`PARSE_FAILED` ikut dicatat, cek kutipan S2 memakai normalisasi spasi yang sama dengan S1.

| Run | II.A.1 | II.C.1 | II.C.2 | Screening 2 | Gagal verifier |
|---|---|---|---|---|---|
| e2e v4 (Top-K, tanpa potong kutipan) | VERIFICATION_FAILED | NOT_PASS | VERIFICATION_FAILED | kategori 0 | 5/7 |
| e2e v5 (Top-K + potong kutipan) | VERIFICATION_FAILED (kutipan REF1 dikarang) | NOT_PASS | PASS | **K2** (`KAT-K2` MATCH) | 1/6 |

v5: load 66 dtk, S1 195 dtk, S2 103 dtk. Satu kegagalan tersisa adalah halusinasi asli (Qwen
menggabungkan dua chunk acuan jadi satu kutipan), jadi penolakan verifier benar.
Catatan substansi untuk reviewer: dasar K2 adalah izin SK Mendikbud, bukan amanat Perpres; perlu dicek manusia.

Temuan utama v3:
- Verifier efektif menolak kutipan karangan, tapi tingkat gagal 44% terlalu tinggi.
- Satu jawaban awal berbahasa Inggris. Prompt perlu menegaskan Bahasa Indonesia.
- TOR pilot hanya 11 chunk dan tidak relevan untuk banyak kriteria, jadi hasil substansi belum bisa dinilai.

### Hasil v5 (baseline sebelum Qwen)

| Kriteria | Status | Citation |
|---|---|---:|
| II.A.1 | INSUFFICIENT_EVIDENCE | 1 |
| II.C.1 | PASS | 1 |
| II.C.2 | INSUFFICIENT_EVIDENCE | 1 |
| IV.A.1 | INSUFFICIENT_EVIDENCE | 1 |
| IV.B.1 | INSUFFICIENT_EVIDENCE | 0 |
| IV.C.1 | INSUFFICIENT_EVIDENCE | 0 |

Screening 2: `recommended_category=1`, basis `C01-Q2: MATCH`, K2–K4 dilewati.

## 3. Checklist run Qwen (user)

- [ ] Terima lisensi `Qwen/Qwen2.5-3B-Instruct` di Hugging Face
- [ ] Tambah Kaggle Secret `HF_TOKEN`, centang untuk notebook
- [ ] Accelerator `GPU T4 x2`, Internet `On`
- [ ] Ubah `RUN_QWEN = True`
- [ ] Run All
- [ ] Unduh `screening1.json` dan `screening2.json`
- [ ] Catat hasil di bagian 2 (baris v6)

## 4. Pekerjaan berikutnya

| No. | Item | Owner | Status | Prioritas |
|---:|---|---|---|---|
| 1 | Run Qwen di Kaggle | Tim LLM | DONE (e2e v3) | — |
| 2 | Bandingkan hasil Qwen vs label manual | Tim LLM | TODO | Tinggi |
| 3 | Ukur latency, token, rasio `VERIFICATION_FAILED` | Tim LLM | DONE (44% gagal) | — |
| 3a | Turunkan gagal verifier: `max_new_tokens`, batasi panjang kutipan, paksa Bahasa Indonesia, log exception `MODEL_ERROR` | Tim LLM | DONE (v5) | — |
| 3b | Minta Top-K RAB + label manual TOR `059.GK.7657.CAA.001` ke tim retrieval/ground truth | Tim LLM | TODO | Tinggi |
| 3c | Sepakati penomoran kriteria (`II.C.1` di XLSX lama vs `II.B.1` di Top-K / PRD) | Tim LLM + backend | TODO | Sedang |
| 4 | Benchmark BM25 vs e5-small (Recall/MRR, offline) | Tim LLM + retrieval | TODO | Sedang |
| 5 | OCR `8 kluster PKPN.pdf` (saat ini 0 chunk) | Tim LLM | DONE (sidecar `.ocr.txt`, tesseract eng; kualitas kasar) | — |
| 3d | Integrasi update acuan biro perencanaan (Drive Okt 2026) + GT tim chunking: korpus v2, `retrieval_query` S2, `src/gt_eval.py` | Tim LLM | DONE (dataset v2, kernel v6) | — |
| 3e | Konfirmasi ke biro: GT C01/C10/C12 mengutip RPJMN, RKP, PKPN full yang ditandai "tidak perlu diekstrak" | Tim LLM + chunking | TODO | Tinggi |
| 6 | Tambah TOR selain pilot ke korpus | Tim LLM | TODO | Sedang |
| 7 | Simpan raw output + attempt untuk audit | Tim LLM | TODO | Sedang |
| 8 | Hapus kernel probe `aitf-hf-secret-probe` | User | TODO | Rendah |
| 9 | Ganti `CorpusRetrievalAdapter` dengan Top-K API | Retrieval | BLOCKED | — |
| 10 | Ganti `ChecklistDatabaseAdapter` dengan PostgreSQL | Backend | BLOCKED | — |
| 11 | RAB terstruktur + rule SBM/BAS | Backend/rule | BLOCKED | — |

## 5. Keputusan yang sudah diambil

| Tanggal | Keputusan |
|---|---|
| 2026-10-23 | Notebook tipis; logic di `04-llm/src/` |
| 2026-10-23 | Model: Qwen lokal via Hugging Face (`Qwen2.5-3B-Instruct`, 4-bit) |
| 2026-10-23 | `HF_TOKEN` hanya lewat Kaggle Secret/env, tidak di-hardcode |
| 2026-10-23 | `technical_status` dipisah dari `status` substantif |
| 2026-10-23 | S1 gagal verifier → `VERIFICATION_FAILED`, bukan kandidat |
| 2026-10-23 | `MATCH` tanpa citation = error verifier |
| 2026-10-23 | `INSUFFICIENT_EVIDENCE` tidak memicu fallback Kategori 4 |
| 2026-10-23 | Notebook Kaggle mandiri (modul inline), korpus via dataset privat |
| 2026-10-23 | `C04-Q3` → `C04-Q2` mengikuti checklist XLSX |
| 2026-10-23 | S2 `required_roles = [TOR]`; acuan pendukung, bukan wajib dikutip |
| 2026-10-23 | Channel RAB terpisah (`search_rab`) |
| 2026-10-23 | RPJMN dan RKP dikecualikan dari korpus |
| 2026-10-28 | Korpus acuan v2 ikut tanda Drive biro: + Renstra PDF, SBM 2027 (PMK 54/2026, KMK 296/2026), Kepmen v3, PMK 41 summary, Perpres 39/2019 & 83/2025, daftar direktif, SBPI PN (OCR). RPJMN/RKP/PKPN full tetap keluar |
| 2026-10-28 | S2 cari acuan pakai kolom `Query` sheet GT; kolom Evidence/Answer hanya untuk skor (`gt_eval.py`), tidak masuk prompt |

## 6. Keputusan terbuka

Lihat `06-open-decisions.md`. Perubahan sejak dokumen itu dibuat:

| No. | Item | Perubahan |
|---:|---|---|
| 1 | Arti `C04-Q3` | Sementara diselesaikan: pakai `C04-Q2` dari checklist. Konfirmasi ke pemilik ground truth. |
| 5 | Source of truth checklist | Demo memakai XLSX; produksi tetap menunggu PostgreSQL. |

## 7. Risiko

| Risiko | Dampak | Mitigasi |
|---|---|---|
| TOR pilot hanya 11 chunk | Evidence tipis, banyak `INSUFFICIENT_EVIDENCE` | Tambah TOR lain |
| BM25 lemah untuk sinonim | RAB/acuan relevan tidak terambil | e5-small di mode Qwen; benchmark |
| Qwen 3B gagal JSON/kutipan exact | Rasio `VERIFICATION_FAILED` tinggi | Retry, prefill `{`, evaluasi; opsi model lebih besar |
| Kuota GPU Kaggle | Run tertunda | Batasi kriteria saat uji |
| Data masked di dataset | Kebocoran | Dataset privat, tanpa data asli tanpa masking |

## 8. Lokasi penting

| Item | Path / URL |
|---|---|
| Pipeline | `06-docs/llm-pipeline/07-pipeline-end-to-end.md` |
| Setup Kaggle | `04-llm/notebooks/KAGGLE_SETUP.md` |
| Notebook Kaggle | `04-llm/notebooks/demo_screening_kaggle.ipynb` |
| Dataset | <https://www.kaggle.com/datasets/raissamarva/aitf-screening-corpus> |
| Checklist sumber | `01-source-data/checklist/Checklist Reviu Analisis (1).xlsx` |
| Test | `PYTHONPATH=04-llm:04-llm/src python3 -m unittest discover -s 04-llm/tests` |
