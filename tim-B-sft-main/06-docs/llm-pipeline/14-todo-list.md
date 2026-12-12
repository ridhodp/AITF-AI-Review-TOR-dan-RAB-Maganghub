# To-do list Tim LLM AITF

Diperbarui 2026-11-12. Tandai `[x]` bila selesai; jangan hapus baris lama.

## A. Input dan format
- [x] A1. Format input disepakati: satu file per TOR, `query_id` sekali per pertanyaan, 8 query S1 x Top-5, ditambah S2 per kategori (K1, K2, K3, K4) masing-masing Top-5, diminta berurutan sampai MATCH. Acuan per query.
- [x] A2. Adapter format baru (`to_cases`) di notebook v3 cell 2. Penggabungan chunk S2 tidak diperlukan karena S2 punya query per kategori.
- [x] A3. Tandai tabel di evidence: atribut `jenis="tabel"` atau `jenis="jadwal"` di tag `<evidence>`, ditambah baris kolom (mis. `Kolom: No | Nama Risiko | Strategi Antisipasi | ...`). Saat ini ekstraksi sudah mengenali tabel dan jadwal (`jenis` per bab), tetapi penanda itu hilang di chunking, adapter, dan prompt.
- [x] A4. Tambahkan aturan tabel di system prompt: cara membaca baris tabel dan jadwal bulan.
- [ ] A5. Pastikan tim retrieval meneruskan `jenis` dan memakai konversi jadwal berwarna ke bulan.
- [x] A6. Rapikan placeholder masking (`[MASKED DAT A]`, `[MASK ED PIC]` menjadi bentuk utuh), di notebook v3 cell 2.
- [x] A7. Presidio (NIP, email, telepon) di notebook v3 cell 3.

## B. Prompt dan baseline (zero-shot)
- [ ] B1. Uji prompt v8 pada 1 TOR; cek apakah verifier terlalu ketat.
- [ ] B2. Perbandingan model zero-shot (E0): Qwen2.5-3B, Qwen3-4B, Qwen3-8B.
- [ ] B3. Ablation tabel: kalimat per baris tanpa penanda / dengan penanda `jenis` / tabel markdown.
- [ ] B4. Ablation lain: pembersihan footer, panjang REF, few-shot 0/1, thinking hidup/mati.

## C. Dataset
- [ ] C1. Jawab ulang dataset dengan format v8, input S2 baru, dan penanda tabel (`sft_v6`).
- [ ] C2. Review manusia 35 TOR val/test sebagai golden, termasuk koreksi WHERE untuk RO dukungan manajemen.
- [ ] C3. Periksa 55 konflik guru di dataset v2.

## D. Notebook dan training
- [ ] D1. Notebook `AITF_LLM_v3` (satu notebook: setup, prompt, data, verifier, model, eksperimen, review).
- [ ] D2. E1 perbandingan model dengan LoRA (konfigurasi sama).
- [ ] D3. E2 target layer: q+v / attention / MLP / semua linear.
- [ ] D4. E3 rank: 8 / 16 / 32.
- [ ] D5. E4 data: hanya asli / + sintetis / oversampling kelas minoritas.
- [ ] D6. E5 learning rate dan epoch.
- [ ] D7. Evaluasi test golden, pilih adapter terbaik, simpan ke Drive `03-llm-progress/models`.

## E. Deploy
- [ ] E1. S2 berurutan: K1, K2, K3, berhenti di MATCH pertama; K4 bila tidak ada yang cocok.
- [ ] E2. Penulis hasil per TOR (JSON gabungan S1 + S2).
- [ ] E3. Form review: tambah kolom "rekomendasi berguna".
- [ ] E4. Uji ulang dengan output asli tim retrieval (vector DB) begitu tersedia.

## F. Rutin
- [ ] F1. Setiap perubahan dicatat di Drive (`LOG.md`, `docs/`).
- [ ] F2. Commit pekerjaan di worktree.

## Selesai
- [x] Ekstraksi jadwal berwarna menjadi kalimat bulan.
- [x] Top-5 tanpa threshold.
- [x] 5W+1H dipecah menjadi 8 pertanyaan, diringkas menjadi 3 output.
- [x] Status S1 hanya PASS/NOT_PASS.
- [x] Rubrik mengikuti Panduan Pengecekan.
- [x] Dataset v2 (400 TOR) di Drive `sft_v5.zip` (format v7).
- [x] Prompt v8 dan verifier bukti di kode (belum diuji ke model).
- [x] Dokumentasi di Drive `docs/` (riwayat prompt, alur pipeline, to-do).

## Catatan 2026-11-12 (notebook AITF_LLM_v3)
- B1, B2, B3, B4: cell ablation siap di notebook v3 (cell 7 dan 8), belum dijalankan di Colab.
- C1: smoke v8 = 3 TOR asli x 12 pertanyaan (36 baris) dengan format input baru dan penanda tabel. Label guru dari Gemini 3.8 Flash karena kuota Claude di 9Router habis (pulih sekitar 92 jam).
- C2: rubrik WHERE diubah: lokasi boleh disimpulkan dari isi TOR (unit pelaksana, wilayah sasaran, dampak nasional). NOT_PASS hanya bila sama sekali tidak bisa ditentukan.
- C3: ditunda atas keputusan Radis.
- D1: notebook v3 dibuat. Cell 9 (LoRA) hanya uji teknis pada data smoke.
- Verifikasi manusia: cell 10 (pilih run terbaik per pertanyaan + masuk akal/tidak), ringkasan skor + manusia di cell 11.

## G. Perubahan pipeline (usulan Pak Badar, 2026-11-12)
Usulan: II.A.1 lewat vector DB acuan (tim retrieval); II.B.1 dan II.B.2 TOR utuh langsung ke LLM tanpa vector; S2 retrieval K1-K4 oleh tim retrieval, LLM S2 oleh Tim LLM. Ukuran TOR utuh (171 TOR, tokenizer Qwen): median 5.116, p90 12.265, maks 27.745 token; 95% <= 16 ribu.

Koordinasi
- [ ] G1. Kirim pesan ke Pak Badar; konfirmasi rubrik II.B.2 (cukup risiko + mitigasi, atau penyebab dan dampak juga wajib).
- [ ] G2. Sepakati format JSON ekstraksi TOR utuh: daftar bagian (id, judul BAB/subbab, teks, `jenis` tabel/jadwal, halaman). A5 pindah ke tim ekstraksi.
- [ ] G3. Sepakati output vector DB II.A.1: acuan [{rank, dokumen, text, skor}] + potongan TOR titik temunya.
- [ ] G4. Perbarui format input per TOR: `sections` (TOR utuh) + `queries` hanya untuk II.A.1 dan K1-K4.

Notebook (prompt, adapter, verifier)
- [ ] G5. Adapter: evidence = bagian TOR (`evidence_id` per bagian), penanda tabel tetap.
- [ ] G6. Prompt II.B.1 TOR utuh: 1 panggilan, 6 sub-jawaban (WHAT, WHY, WHO, WHEN, WHERE, HOW) masing-masing bukti/reasoning/status/rekomendasi.
- [ ] G7. Prompt II.B.2 TOR utuh.
- [ ] G8. Prompt II.A.1: bukti dari acuan + potongan TOR; tanpa acuan cocok = NOT_PASS.
- [ ] G9. Verifier untuk sub-jawaban II.B.1 dan `evidence_id` bagian.
- [ ] G10. Agregasi: II.B.1 dari 6 sub-jawaban dalam satu jawaban (bukan 6 kasus).
- [ ] G11. Fallback: TOR > 16 ribu token kembali ke Top-5 per pertanyaan.
- [ ] G12. `max_len` inferensi naik (16-20 ribu); ukur VRAM L4.

Eksperimen
- [ ] G13. Ablation B5: TOR utuh vs Top-5 pada 3 TOR smoke (Qwen3-4B, Qwen3-8B): lolos verifier, cocok guru, latency, VRAM, cek manual bukti di tengah/akhir dokumen.
- [ ] G14. Sisa run Colab cell 8 (few_shot, rubrik_singkat, ref_dipotong, thinking) ditunda sampai B5; Gemma/Llama di cell 7 tetap dijalankan.

Dataset dan training
- [ ] G15. Smoke v9: 3 TOR dengan format input baru + label guru.
- [ ] G16. sft_v6: jawab ulang II.B.1 dan II.B.2 dengan TOR utuh (setelah B5 terbukti); II.A.1 dan S2 tetap format query.
- [ ] G17. LoRA untuk input panjang: gradient checkpointing, batch 1, estimasi waktu dan VRAM di L4.

Deploy dan dokumentasi
- [ ] G18. Penulis hasil per TOR mengikuti struktur baru.
- [ ] G19. Revisi `13-alur-pipeline-lengkap.md`, diagram pipeline, BRAINSTORM, LOG.

## Pembaruan 2026-11-20 (to-do aktif, menggantikan G5-G17 yang memakai TOR utuh)

Pipeline sekarang mengikuti `20-pipeline-lengkap-s1-s2-teman.md` (pemetaan bagian, jendela <=2.000 token, call tetap). Item G5-G17 (TOR utuh ke LLM) tidak dikerjakan lagi.

### Cek ulang dataset v9 (2026-11-20, `dataset/scripts/cek_v9.py`)
Hasil: tidak ada salinan dari 171 TOR asli maupun data teman (yang sama hanya kalimat peraturan di Dasar Hukum); antar-keluarga v9 hanya 16 bagian non-Dasar-Hukum dengan kemiripan 30-57% (jadwal bulan, latar belakang); varian sekeluarga ditulis ulang (median 3%). Masalah:
1. **Frasa template di kasus negatif, 136 kasus.** Semua dokumen memakai kalimat contoh spesifikasi apa adanya, dan kalimat itu tidak muncul di kasus lain, jadi label bisa ditebak dari satu kalimat: when=samar 27/27, a1=umum_saja 23/23, who=umum 27/27, how=samar 34/34, risk=generik 25/25.
2. Nama RO kembar antar-keluarga (spesifikasi: harus unik): 11 dokumen dalam 4 kelompok ("Layanan Dukungan Manajemen Internal" x4, "Riset dan Inovasi" x3, "Layanan Manajemen Internal" x2, "Pelatihan dan Pengembangan Kompetensi SDM" x2); beberapa tidak cocok dengan kegiatannya (C0062 Inspektorat, C0161 sistem informasi).
3. Angka biaya Rp1.450.000.000 muncul di 40 dokumen (18%).
4. 11 dokumen punya kalimat berulang di dalam dokumen (kecil).

### Dataset (prioritas sekarang)
- [ ] V1. Perbaiki 136 kasus frasa template: tulis ulang hanya bagian terkait dengan kalimat samar yang beragam; ubah `gen_v9.py` dan spesifikasi 15 agar memberi beberapa contoh frasa dan meminta kalimat sendiri.
- [ ] V2. Ganti nama RO yang kembar (11 dokumen) dan variasikan angka biaya.
- [ ] V3. Jalankan ulang `cek_v9.py`; tambahkan cek frasa template dan RO unik ke cek otomatis `gen_v9.py`.
- [ ] V4. Lanjutkan D1: keluarga D (35/200) lalu E/F saat kuota Gemini pulih (target 600).
- [ ] V5. Spesifikasi D2 (input format checklist untuk TOR sintetis) dan D3 (jawaban guru: penilai, ekstraktor, perangkum).
- [ ] V6. D4: verifier, cocokkan dengan label manifest, split per keluarga; 57 kode TOR asli yang juga ada di data teman masuk split yang sama dengan teman atau dikeluarkan dari test.
- [ ] V7. D5: 171 TOR asli dijawab ulang format v8.1 (dataset v1/v2 masih format v7, tidak dipakai langsung).
- [ ] V8. Keputusan data teman: minta izin; bila dipakai, hanya teks bagian sintetis sebagai input, dijawab ulang guru kita.

### Kontrak dan koordinasi
- [ ] K1. Kontrak output v0 + JSON Schema + validator (`output_contract.py`); usulan: `kutipan` diganti `isi`, nama sub-unsur II.B.1 lebih rinci.
- [ ] K2. Sepakati kontrak dengan tim LLM teman, backend, frontend (dok. 19 §7).
- [ ] K3. Usulan ke retrieval (dok. 18 §5): beberapa bagian per unsur II.B.1, penanda tabel, acuan II.A.1 dari semua dokumen, file checklist S2.
- [ ] K4. Lima keputusan dok. 20 §8 (batas 4.096 token, perangkum selalu dipanggil, koleksi Kepmen, aturan semua NOT_MATCH, base model bersama).
- [ ] K5. G1: konfirmasi rubrik II.B.2 ke Pak Badar.

### Model (setelah dataset)
- [ ] M1. Baseline zero-shot di L40 (Qwen 7-8B) dengan pipeline dok. 20.
- [ ] M2. LoRA multi-tugas (penilai, ekstraktor, perangkum).
- [ ] M3. Evaluasi pada test per keluarga + golden manusia (C2).

### Rutin
- [ ] F2. Commit pekerjaan sejak 2026-11-12 (dok. 14-20, adapter, kontrak, notebook) tanpa file data.

### Status 2026-11-20 sore
- [x] F2. Commit `1e82254` (dok. 14-20, adapter, kontrak, notebook, gen_v9, cek_v9), lokal, belum push.
- [x] V1/V2 (selesai 2026-11-20 malam dengan `cc/claude-sonnet-5-5` atas permintaan Radis: 117 dokumen, 0 gagal, template 136→0, RO kembar 11→0; lihat `dataset/v9/REPORT.md`). Catatan awal: `dataset/scripts/fix_v9.py` siap (141 paragraf template + 7 nama RO; salinan asli di `dataset/v9/docs_sebelum_fix_20261120/`). Belum jalan: semua model Gemini di 9Router (antigravity) membalas HTTP 403. `tunggu_gemini.sh` mencoba tiap 15 menit selama 12 jam, lalu menjalankan fix dan `cek_v9.py` (hasil di `dataset/v9/cek_setelah_fix.out`).
- [x] V2b. Angka biaya tidak diubah: angka Rp selalu disertai terbilang dan rincian tabel, mengubahnya berisiko merusak jumlah; biaya bukan butir tim kita.
- [x] V3. `gen_v9.py`: kalimat contoh dihapus dari KASUS, `check_format` menolak kalimat contoh lama, `ro_title` diperbaiki (cek RO unik sebelumnya tidak berjalan). Spesifikasi 15 diperbarui. 10 tes lolos.
- [x] Ukur token dan ambang jendela: `04-llm/src/token_budget.py`, hasil dan usulan di `21-ambang-jendela-call-fleksibel.md` (max_model_len 8.192, B 6.000-7.200, call fleksibel).
