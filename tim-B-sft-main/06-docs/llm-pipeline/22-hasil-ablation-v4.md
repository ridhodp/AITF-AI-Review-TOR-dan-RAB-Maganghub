# Hasil ablation v4: model x ambang jendela (2026-11-21)

Notebook: `04-llm/notebooks/AITF_LLM_v4.ipynb` (sel v4 di bawah sel v3). Hasil eksekusi: `04-llm/outputs/AITF_LLM_v4_hasil.ipynb` dan `04-llm/outputs/ablation_v4/<model>_B<B>/` (tidak masuk git, berisi isi TOR).

## 1. Desain

| Hal | Isi |
|---|---|
| Dokumen | 15 TOR: 12 sintetis v9 (label rancangan manifest) + 3 TOR asli smoke (label guru Gemini, silver) |
| Pertanyaan | II.A.1, 6 unsur II.B.1, II.B.2, K1-K4 = 12 per TOR, 180 total, 163 berlabel (REVIEW dikeluarkan) |
| Model | Qwen2.5-7B, Qwen3-8B (thinking mati), Gemma-3-12B, Ministral-8B, Llama-3.2-3B (Llama-3.1-8B belum diizinkan HF) |
| Ambang B | 2.000 dan 6.000 token TOR per jendela; >1 jendela → ekstraktor per jendela + perangkum |
| Prompt | v8.1 (penilai) + ekstraktor dan perangkum v4 |
| Decoding | vLLM 0.30, greedy, maks 1.024 token jawaban, 1 kali ulang bila gagal verifier |
| GPU | A100 40 GB Colab (L40 tidak ada di Colab). Dua run di L4 hilang karena VM dilepas saat kernel idle (±9 CU); run A100 5,6 CU |

## 2. Hasil otomatis

| Konfigurasi | Lolos verifier | Akurasi S1 | Recall NOT_PASS | Presisi NOT_PASS | II.B.1 6/6 | Akurasi kategori | Call/TOR | Detik/TOR (A100) |
|---|---|---|---|---|---|---|---|---|
| **qwen3-8b B2000** | **83,9** | 74,8 | **53,3** | 51,6 | 53,3 | 14,3 | 26,0 | 9,1 |
| qwen3-8b B6000 | 73,3 | 71,4 | 46,7 | 53,8 | 40,0 | 21,4 | 18,6 | 12,5 |
| gemma3-12b B2000 | 71,7 | **75,6** | 30,0 | 56,2 | 40,0 | 21,4 | 28,1 | 17,1 |
| gemma3-12b B6000 | 59,4 | 74,8 | 20,0 | **85,7** | 33,3 | **42,9** | 20,3 | 18,5 |
| qwen2.5-7b B2000 | 66,1 | 63,0 | 53,3 | 39,0 | 66,7 | 14,3 | 28,3 | 6,0 |
| qwen2.5-7b B6000 | 47,8 | 66,4 | 46,7 | 45,2 | **73,3** | 14,3 | 22,1 | 6,4 |
| ministral-8b B2000 | 33,9 | 70,6 | 40,0 | 52,2 | 60,0 | 0,0 | 31,2 | 13,7 |
| ministral-8b B6000 | 18,9 | 66,4 | 26,7 | 66,7 | 60,0 | 28,6 | 24,2 | 19,9 |
| llama3.2-3b B2000 | 42,8 | 39,5 | 53,3 | 31,4 | 66,7 | 28,6 | 30,6 | 5,9 |
| llama3.2-3b B6000 | 25,6 | 37,0 | 43,3 | 36,1 | 66,7 | 21,4 | 23,7 | 7,0 |

Catatan: 15 TOR terlalu sedikit untuk membedakan model dengan selisih beberapa poin; angka ini untuk arah, bukan keputusan akhir. Akurasi kategori hanya dari 14 TOR berlabel.

## 3. Kenapa B 6.000 lebih buruk dari B 2.000

Bukan karena konteks panjang membuat penalaran lebih buruk, tetapi **kontrol format output**:
1. **Bukti tidak berhenti di 3.** Model mendaftar puluhan bukti sampai jawaban terpotong di 1.024 token → JSON rusak. Semua 40 parse gagal Qwen3 B6000 adalah jawaban terpotong (B2000: 6). Makin banyak evidence, makin panjang daftar.
2. **Menyalin template**: `"bagian": "judul bagian evidence"` disalin dari system prompt → BAGIAN_MISMATCH.
3. Satu TOR asli (4492.EBD.002) terekstrak sebagai satu bagian "Sampul", sehingga model menulis judul bab asli dan dianggap salah verifier.

Perbaikan sebelum memutuskan B: skema JSON terpandu (vLLM structured output, `bukti` maks 3), maks token 1.536, contoh `bagian` diganti "isi dengan nilai atribut sumber". Usulan dok. 21 (B 6.000) belum terbantah; perlu diuji ulang setelah perbaikan ini.

## 4. Penilaian Claude sebagai grader (qwen3-8b B2000)

Dibaca: semua 50 jawaban yang tidak cocok label, dan 14 sampel acak dari 114 yang cocok.

| Kelompok | Jumlah | Contoh | Penilaian |
|---|---|---|---|
| **Gagal di perangkum** (lebih dari 1 jendela) | 13 | Kandidat dibuang verifier (BAGIAN_MISMATCH), perangkum menerima "(tidak ada kandidat)" lalu NOT_PASS, padahal catatan jendela menyebut bukti ada (C0058 HOW, C0032 K1, C0163 WHERE). C0058 WHEN: kandidat valid "1 Januari-31 Desember 2026" tetapi NOT_PASS karena tabel jadwal tidak terbaca | Kesalahan pipeline, bukan model. Mendukung keputusan versi sederhana (penilai per jendela + OR) |
| Label/rubrik tidak sejalan (jawaban model masuk akal) | 8 | WHO "masyarakat secara umum" → PASS sesuai rubrik "menyebut pihak"; WHEN "sepanjang tahun 2027" → PASS sesuai rubrik "menyebut waktu"; WHERE dari unit pelaksana → PASS sesuai rubrik; WHY/WHAT samar padahal dokumen ternyata menjelaskan kebutuhan/indikator | Rubrik v8.1 lebih longgar daripada kasus samar v9. Rubrik perlu diperketat atau label disesuaikan |
| Model terlalu longgar pada kasus samar | 6 | HOW "akan dijabarkan secara tersendiri" → PASS; WHERE tanpa petunjuk geografis → PASS; WHAT "Layanan Pendukung" → PASS | Kesalahan model |
| II.A.1 dibaca sebagai "semua acuan wajib" | 3 | Kepmen 934 disebut, atau PN 3 + Renstra disebut, tetapi NOT_PASS karena PKPN/direktif Presiden tidak ada | Kesalahan model; rubrik perlu "cukup salah satu" |
| II.B.2 terlalu ketat | 2 | Risiko + mitigasi lengkap, NOT_PASS karena "tidak ada penilaian/indikasi risiko" (teks pertanyaan menyebutnya, rubrik tidak) | Pertanyaan dan rubrik bertentangan; keputusan G1 (Pak Badar) |
| S2 salah kategori | 10 | K1 dari "UU Keuangan Negara"; K2 dari kalimat yang sebenarnya definisi K3; K3 untuk literasi publik; 2 kasus asli diperdebatkan | Kesalahan model; S2 paling lemah di semua model |
| K4 | 3 | Semua RO "terkait tugas fungsi Satker", jadi K4 selalu NOT_MATCH | Definisi K4 sulit dinilai LLM; perlu ciri yang bisa diamati |
| Data rusak / status tidak konsisten / parse | 5 | 4492.EBD.002 satu bagian; reasoning WHERE menyimpulkan nasional tetapi status NOT_PASS; 2 parse gagal | |

Sampel yang cocok label: 12 dari 14 benar dengan alasan yang benar (WHO dengan daftar pihak, WHEN dengan jadwal per tahap, HOW dengan tahapan, II.A.1 NOT_PASS untuk "kemajuan bangsa dan digitalisasi"); 1 kebetulan (K2 MATCH karena "dana APBN"); 1 prosedural.

Ringkas: dari 50 ketidakcocokan, sekitar 13 masalah pipeline (sudah diputuskan diganti), 8 masalah label/rubrik, 5 data/format, dan sekitar 24 kesalahan model (terutama S2, kasus samar, II.A.1).

## 5. Kesimpulan dan tindak lanjut

1. **Model dasar**: Qwen3-8B (thinking mati) paling seimbang: lolos verifier tertinggi, recall NOT_PASS tertinggi bersama Qwen2.5, cepat (9 detik/TOR di A100), memori ±16 GB bobot (muat L40 dengan sisa KV besar). Gemma-3-12B akurasi S1 sedikit lebih tinggi tetapi hanya menangkap 20-30% TOR yang kurang. Llama-3.2-3B tidak layak (parse gagal 22-33%).
2. **Multi-jendela**: perangkum gagal 13 kali → ganti dengan versi sederhana (penilai per jendela + OR/AND, dok. 21 revisi).
3. **Format output**: skema JSON terpandu + bukti maks 3 + perbaikan contoh `bagian`, lalu ulang B 2.000 vs 6.000.
4. **Rubrik v8.3**: II.A.1 "cukup salah satu acuan spesifik"; WHO "pihak spesifik, bukan hanya masyarakat umum"; WHEN "tahapan/bulan, bukan hanya tahun anggaran"; WHAT "keluaran konkret, bukan nama generik"; HOW "cara konkret, bukan 'akan dijabarkan'"; WHERE disejajarkan dengan kasus v9; II.B.2 tunggu G1.
5. **S2**: rubrik K1-K4 perlu ciri yang bisa diamati dan contoh; K4 dinilai sebagai "tidak ada ciri K1-K3" (kode), bukan pertanyaan terpisah. Kandidat utama LoRA.
6. **Data**: ekstrak ulang 4492.EBD.002; uji berikutnya pada 19 TOR retrieval baru (adapter v2).

## 6. Tindak lanjut yang sudah dikerjakan (2026-11-21)

- Prompt v8.3 (dok. 12): bukti tanpa batas, `bagian` salin atribut sumber, II.A.1 cukup satu, rubrik samar diperketat, WHO umum tetap PASS.
- Label v9 `who=umum` → PASS (`gen_v9.py` PASS_VALUES dan manifest; salinan lama `manifest.sebelum_who_20261121.jsonl`). Dua dari 15 TOR uji berubah (C0058, C0104-2).
- Versi sederhana: `ablation_core.gabung()` (OR, AND untuk K4, tanda II.A.1, saringan verifier), `run_ablation.py` tanpa ekstraktor/perangkum, ulang sekali untuk jawaban terpotong. Tes: `test_ablation_core.py`.
- Notebook v4: memakai v8.3 dan versi sederhana, `RUN_MODELS`, hasil ke Drive bila ter-mount, metrik dengan interval 95% dan n, kolom terpotong dan tanda reviewer. Bundel dibangun ulang dengan 15 dokumen yang sama (`ABL_DOCS`).
- Belum: run GPU ulang (v8.3, Qwen3-8B, B 2.000 vs 6.000) dan perbaikan S2 (menunggu diskusi).

## 7. Perbaikan dataset dan sisi tim LLM (2026-11-21, lanjutan)

**Dataset TOR asli: bab dipecah ulang** (`dataset/scripts/resection_extracted.py` → `dataset/extracted_v2/`, `dataset/extracted/` tidak diubah).
- Sasaran: TOR dengan ≤ 3 bagian atau bagian > 6.000 token. Dipecah pada baris judul "A./1./IV. ..." yang memuat kosakata bab TOR; baris indikator (Nilai, Persentase, Jumlah, ...) dan butir daftar tidak dianggap judul.
- Hasil: **17 TOR** dipecah ulang (1-3 bagian → 8-14 bab). Contoh 4492.EBD.002: 1 bagian "Sampul" → Sampul, Obyektif, Latar Belakang, Ruang Lingkup, KPI, Analisis Biaya Manfaat, Penerima Manfaat, Metode, Manajemen Risiko, Workplan; 7441.FAE.001: Sampul 11.956 token → 10 bab.
- Sisa untuk tim ekstraksi: beberapa bab memang panjang (mis. Latar Belakang 3.621 token) dan Sampul NOCODE-9861 masih 2.559 token.

**S2 satu call (usulan A)** di `ablation_core.py`: satu prompt berisi ciri K1-K3 yang bisa diamati dan daftar "bukan ciri" (daftar UU umum, dana APBN, manfaat umum). Model menjawab per K `{ada, bukti, alasan}`; kode memilih K pertama yang cirinya ada dan buktinya lolos cek, selain itu K4. Bagian TOR yang dipakai = gabungan bagian K1-K3 (sama untuk semua kategori). Bila kategori model berbeda dengan keputusan kode, diberi tanda reviewer. Call S2 per TOR: 1 (sebelumnya 1-4). Tes: `test_ablation_core.py`.

**Verifier**: nama bagian juga diterima bila judul itu ada di dalam potongan evidence (bab yang tergabung).

Dengan perubahan ini call per TOR pada 15 TOR uji: B 2.000 = 14,4, B 6.000 = 9,7 (run v8.1: 26,0 dan 18,6 untuk Qwen3-8B). Belum diuji dengan model sungguhan.
