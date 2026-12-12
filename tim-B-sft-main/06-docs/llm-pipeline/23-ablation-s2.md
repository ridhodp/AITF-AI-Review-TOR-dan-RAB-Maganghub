# Ablation Screening 2 (kategorisasi RO), 2026-11-21

Notebook: `04-llm/notebooks/AITF_LLM_v5.ipynb` (cell v5). Hasil eksekusi: `04-llm/outputs/AITF_LLM_v5_hasil.ipynb`, data `04-llm/outputs/s2_ablation/` (tidak masuk git). Skrip: `build_s2_bundle.py`, `s2_ablation.py`, `run_s2_ablation.py`.

## 1. Input dan distribusi token

Input S2 meniru pipeline II.A.1: bagian TOR terpetakan (peta luas) + acuan Top-3 BM25 per kategori (filter seperti tim retrieval: K1 PKPN/PN/direktif Presiden, K2 direktif Presiden/Perpres, K3 Renstra) + definisi Kepmen K1-K4. BM25 atas acuan ringkas menggantikan vector DB.

Distribusi token (tokenizer Qwen2.5, 397 TOR: 226 v9 + 171 asli):

| Input | Median | p75 | p90 | p95 | Maks |
|---|---|---|---|---|---|
| TOR utuh, asli | 5.107 | 8.375 | 12.238 | 16.532 | 27.696 |
| TOR utuh, v9 | 4.117 | 7.166 | 9.717 | 13.406 | 18.293 |
| Bagian TOR K1 | 1.271 | 1.862 | 3.198 | 3.759 | 10.296 |
| Bagian TOR K2 | 1.925 | 3.224 | 4.748 | 6.358 | 21.004 |
| Bagian TOR K3 | 1.264 | 1.797 | 3.044 | 3.997 | 16.729 |
| Bagian TOR gabungan K1-K3 | 2.005 | 3.304 | 4.928 | 6.557 | 21.004 |
| Acuan Top-3 per kategori | 880-1.015 | | | | |

**Batas token TOR per call = median** (keputusan Radis): K1 1.271, K2 1.925, K3 1.264, gabungan 2.005. Hasilnya 50% TOR 1 call, ±32% 2 call, ±17% ≥ 3 call; rata-rata 1,8 call per kategori (maks 10-16). Pada run: P1 per-K 8,2-12,4 call/TOR, satu call 2,2-2,6 call/TOR.

## 2. Desain

100 TOR (25 per kategori; 98 sintetis v9 dengan label rancangan + 2 TOR asli label guru). A100 40 GB, vLLM 0.30, greedy, maks 2.048 token jawaban, 1 kali ulang bila gagal cek/terpotong. Dipangkas atas permintaan Radis: B p95 dan Ministral-8B tidak dijalankan. Biaya 8,0 CU.

| Varian | Isi |
|---|---|
| P1 per-K | 4 call (K1, K2, K3, K4) per jendela, prompt S2 v8.1, kategori = MATCH pertama |
| P2 satu call ciri | 1 call per jendela, ciri K1-K3 {ada, bukti, alasan} + daftar bukan-ciri, kategori diputuskan kode (v8.3) |
| P3 ciri + contoh | P2 + 4 contoh singkat (ciri dan bukan-ciri) |
| P4 langsung | 1 call, model langsung memberi kategori + bukti |
| P5 tanpa acuan | P2 tanpa evidence REF (definisi tetap di system prompt) |

## 3. Hasil

| Model | Varian | Akurasi (95% CI) | Macro-F1 | K1 P/R | K2 P/R | K3 P/R | K4 P/R | Cek gagal | Call/TOR | Token in/TOR | Detik/TOR |
|---|---|---|---|---|---|---|---|---|---|---|---|
| **Qwen3-8B** | **P5 tanpa acuan** | **59 (49-68)** | **57,8** | 93/56 | 77/80 | 42/80 | 45/20 | 20% | 2,30 | **5.972** | **1,5** |
| Qwen2.5-7B | P2 satu call ciri | 52 (42-62) | 48,6 | 55/96 | 83/20 | 40/48 | 55/44 | 27% | 2,55 | 16.445 | 2,0 |
| Qwen3-8B | P4 langsung | 51 (41-61) | 44,3 | 57/96 | 64/28 | 42/72 | 50/8 | 10% | 2,22 | 14.019 | 3,0 |
| Qwen3-8B | P3 ciri + contoh | 43 (34-53) | 39,5 | 100/28 | 70/56 | 31/84 | 17/4 | 10% | 2,37 | 15.704 | 3,4 |
| Qwen3-8B | P2 satu call ciri | 35 (26-45) | 32,2 | 100/24 | 71/40 | 26/76 | 0/0 | 17% | 2,48 | 16.142 | 3,6 |
| Qwen3-8B | P1 per-K | 31 (23-41) | 22,2 | 31/92 | 36/16 | 29/16 | 0/0 | 7% | 8,19 | 22.782 | 4,2 |
| Gemma-3-12B | P1 per-K | 29 (21-39) | 24,7 | 31/60 | 20/32 | 55/24 | 0/0 | 8% | 9,81 | 22.936 | 7,4 |
| Gemma-3-12B | P2 satu call ciri | 26 (18-35) | 15,3 | 26/92 | 50/4 | 50/4 | 17/4 | 15% | 2,40 | 12.745 | 4,0 |
| Qwen2.5-7B | P1 per-K | 22 (15-31) | 19,9 | 29/24 | 25/20 | 24/44 | 0/0 | 50% | 12,43 | 37.346 | 3,9 |

P/R = presisi/recall (%). Matriks kebingungan Qwen3-8B P5 (baris label, kolom prediksi): K1 → 14/5/4/2; K2 → 0/20/4/1; K3 → 1/1/20/3; K4 → 0/0/20/5.

## 4. Temuan

1. **Per-K (P1) paling buruk dan paling mahal** di ketiga model (22-31%, 8-12 call/TOR). Model menjawab MATCH terlalu mudah pada kategori awal (Qwen3 K1 recall 92% dengan presisi 31%), dan urutan K1→K4 mengunci kesalahan itu. Satu call untuk semua kategori lebih baik dan 3-5 kali lebih murah.
2. **Acuan BM25 merugikan** (Qwen3: P2 35% → P5 tanpa acuan 59%; token in/TOR turun dari 16 ribu ke 6 ribu). Model memakai isi acuan (Renstra, daftar direktif) sebagai alasan untuk menandai ciri, sehingga K3 dan K1 terlalu sering "ada". Catatan: acuan di sini BM25 atas acuan ringkas, bukan vector DB tim retrieval; acuan asli perlu diuji terpisah.
3. **Contoh singkat membantu** (P2 35% → P3 43%), dan **kategori langsung (P4) 51%** lebih baik dari ciri per K dengan acuan. Varian terbaik (P5) belum digabung dengan contoh atau tanpa-acuan + langsung.
4. **Model**: Qwen3-8B terbaik dengan P5; Qwen2.5-7B kuat dengan P2 (52%, K1 recall 96%) tetapi cek gagal 27%; Gemma-3-12B lemah di S2 (menandai K1 hampir untuk semua TOR).
5. **K4 tetap tersulit** (recall 0-44%). Penilaian grader atas K4 → K3 (Qwen3 P5, 20 kasus):
   - Bukti palsu lolos verifier: isi bukti menyalin definisi K3 dari prompt ("RO terkait sasaran Renstra ...") atau berisi kesimpulan model, bukan kutipan TOR (V9-B0015, V9-C0015). Verifier hanya mengecek angka/bulan dan nama bab.
   - Label v9 dipertanyakan: beberapa TOR K4 memakai "Program Dukungan Manajemen" atau klasifikasi RO "Dukungan Manajemen Internal" di Sampul (V9-C0028, C0030, C0066), yang memang ciri K3 menurut Kepmen.
   - Model menyimpulkan terlalu jauh (pelatihan teknisi pompa air irigasi dianggap mendukung layanan → K3).
6. **K1 recall Qwen3 rendah** pada P5 (56%): RO OM, PNBP inti, dan arahan Presiden dinilai "tidak ada bukti wajib dan mengikat" bila TOR tidak memakai kata kunci yang persis.

## 5. Rekomendasi

1. **Prompt S2 = satu call tanpa acuan retrieval** (definisi Kepmen di system prompt), Qwen3-8B, batas median (2.005 token, ±2,3 call/TOR). Uji berikutnya: P5 + contoh, dan P4 tanpa acuan.
2. **Verifier bukti**: tambah cek tumpang tindih kata antara `isi` dan teks evidence (mis. minimal 50% kata isi ada di evidence), agar salinan definisi dan kesimpulan model tidak lolos. Berlaku juga untuk S1.
3. **Ciri K3** dipersempit: "RO berupa layanan dukungan manajemen internal (keuangan, kepegawaian, umum, perencanaan)", bukan sekadar nama Program; ciri K1 diberi contoh frasa OM/PNBP/arahan Presiden.
4. **Data v9 K4**: audit TOR K4 yang memakai program/klasifikasi Dukungan Manajemen (relabel ke K3 atau tulis ulang Sampul).
5. **Acuan vector DB asli** diuji terpisah pada TOR retrieval (S2 baru ada untuk CAA.001); sampai terbukti membantu, S2 tidak memakai acuan.
