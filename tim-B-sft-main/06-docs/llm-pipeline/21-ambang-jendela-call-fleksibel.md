# Ambang jendela dan jumlah call fleksibel per pertanyaan (2026-11-20)

Status: **usulan Tim LLM (Radis)**. Menggantikan keputusan dok. 20 §8 no. 1 (batas 4.096 token, maks 2 jendela 2.000 token) dan no. 2 (perangkum selalu dipanggil). Hanya bagian tim kita: II.A.1, II.B.1 (6 unsur), II.B.2, S2 K1-K4.

Arahan Radis: call per pertanyaan sedikit saja (1-2), tiap call memakai konteks besar supaya daya komputasi terpakai penuh. Bila isi TOR untuk satu pertanyaan melebihi satu jendela, sambung ke call berikutnya, lalu hasilnya dirangkai lagi.

## 1. Cara ukur

`04-llm/src/token_budget.py`, tokenizer Qwen2.5. Untuk tiap TOR dan tiap pertanyaan, bagian TOR dipilih dengan pemetaan judul bab (SECTION_MAP + usulan dok. 20: Sampul untuk WHERE, K4 = K3), lalu tokennya dijumlah. Korpus: 171 TOR asli (`dataset/extracted`) dan 226 TOR sintetis v9.

Overhead tetap per call, diukur dari prompt v8.1 dan jawaban guru smoke: system + kriteria + rubrik maks 588 token, jawaban maks 405 token, jadi dibulatkan **1.000 token**. Acuan dari vector DB: II.A.1 1.200, S2 1.000.

## 2. Distribusi token evidence TOR per pertanyaan

TOR asli (171), pemetaan sekarang:

| Pertanyaan | Tanpa bagian cocok | Median | p90 | p95 | p99 | Maks |
|---|---|---|---|---|---|---|
| II.A.1 | 0% | 2.409 | 5.240 | 6.682 | 15.343 | 20.994 |
| WHAT | 0% | 1.270 | 4.452 | 5.833 | 15.343 | 16.243 |
| WHY | 31% | 1.332 | 4.147 | 5.331 | 9.524 | 20.119 |
| WHO | 15% | 212 | 889 | 1.252 | 1.928 | 2.222 |
| WHEN | 18% | 530 | 2.824 | 4.201 | 9.570 | 11.696 |
| WHERE | 0% | 1.997 | 6.221 | 7.926 | 15.343 | 16.774 |
| HOW | 14% | 475 | 3.116 | 5.501 | 7.376 | 10.567 |
| II.B.2 | 44% | 362 | 967 | 1.268 | 2.068 | 2.068 |
| K1 | 0% | 1.148 | 4.453 | 5.257 | 9.487 | 15.343 |
| K2 | 0% | 1.718 | 4.873 | 6.257 | 15.343 | 20.987 |
| K3 = K4 | 0% | 1.363 | 4.568 | 5.935 | 15.343 | 16.781 |

TOR utuh: median 5.116, p90 12.262, p95 16.564, maks 27.739 token. TOR v9 lebih pendek: median 4.084, p95 13.416, maks 18.300.

Catatan:
- Nilai 15.343 di banyak baris berasal dari satu TOR (7441.FAE.001) yang seluruh isinya terekstrak sebagai satu bagian "Sampul". Ini masalah ekstraksi, bukan TOR panjang. Satu TOR lain (NOCODE-f536...) punya bagian 15.913 token.
- **Pemetaan luas** (usulan, `MAP=luas`): WHY tanpa bagian cocok turun dari 31% ke 12% (TOR asli), WHEN v9 dari 25% ke 7%, II.B.2 v9 dari 42% ke 28%. Angka 28% itu sama dengan kasus v9 yang memang dirancang tanpa bab risiko (tidak_ada 32 + di_bagian_lain 31 = 63/226), jadi peta luasnya tepat. II.B.2 TOR asli tetap 44%: hampir separuh TOR asli memang tidak punya bab risiko. WHO luas perlu dirapikan dulu karena kata "manfaat" juga cocok dengan "Analisis Biaya dan Manfaat".

## 3. Simulasi ambang B (token evidence TOR per jendela)

Bagian dimasukkan berurutan ke jendela ≤ B; bagian yang lebih besar dari B dipecah. Panggilan dihitung untuk 12 pertanyaan (II.A.1, 6 unsur, II.B.2, K1-K4 semuanya, kasus S2 terburuk). Bila lebih dari 1 jendela, ditambah 1 call perangkum.

TOR asli (171):

| B | 1 jendela | ≤ 2 jendela | Maks jendela | Call per TOR (rata-rata) | Token diproses per TOR (median) |
|---|---|---|---|---|---|
| 2.000 (dok. 20) | 71,2% | 80,1% | 13 | 21,3 | 40.612 |
| 3.000 | 81,1% | 89,9% | 10 | 17,3 | 33.941 |
| 4.000 | 88,4% | 94,8% | 8 | 15,0 | 32.091 |
| 5.000 | 92,2% | 96,8% | 6 | 14,0 | 31.505 |
| **6.000** | **95,5%** | **98,0%** | **5** | **13,2** | **31.464** |
| 8.000 | 98,4% | 99,4% | 4 | 12,4 | 31.464 |
| 12.000 | 99,2% | 99,6% | 4 | 12,2 | 31.464 |
| 16.000 | 99,6% | 99,7% | 3 | 12,1 | 31.464 |

TOR v9 (226): B 6.000 memberi 99,1% satu jendela, 99,7% ≤ 2, maks 3; B 8.000 memberi 99,4% / 100% / maks 2.

Yang terlihat:
- Jendela kecil (2.000) memecah satu pertanyaan menjadi banyak call: 21 call per TOR dan 30% lebih banyak token diproses, karena overhead prompt terulang dan ada perangkum.
- Mulai B 6.000, jumlah call hampir sama dengan satu call per pertanyaan, dan token diproses tidak turun lagi. Menaikkan B di atas 8.000 hampir tidak mengurangi call, tetapi memperpanjang konteks latih.

## 4. Usulan ambang

| Hal | Nilai |
|---|---|
| `max_model_len` | **8.192** |
| B (evidence TOR per call) | 8.192 − 1.000 overhead − acuan: **II.A.1 6.000**, K1-K4 6.200, II.B.1 dan II.B.2 7.200 |
| Hasil pada TOR asli | ±95-97% pertanyaan selesai dalam 1 call, ±98% dalam ≤ 2 jendela, maks 5 jendela |
| Call per TOR | ±13 (12 pertanyaan + perangkum yang jarang dipakai); lebih sedikit bila S2 berhenti di MATCH awal |
| Cadangan | B 8.000 (`max_model_len` 10.240) bila uji GPU menunjukkan LoRA 10 ribu token muat di L40; menambah 1 jendela pada ±3% pertanyaan saja |

Alasan memilih 8.192, bukan lebih besar: konteks latih LoRA yang lebih panjang menaikkan memori dan waktu latih, sedangkan call per TOR sudah mendatar di 6.000-8.000.

## 5. Alur call fleksibel per pertanyaan

```
bagian TOR terpetakan (peta luas) ──► total token T
   │  T = 0          → fallback Top-5 hybrid (retrieval) → 1 call penilai
   │  T ≤ B          → 1 call penilai (format v8.1, jawaban final langsung)
   │  T > B          → pecah ke k = ceil jendela ≤ B (tidak memotong baris tabel)
   │                    k call ekstraktor (paralel) → kandidat bukti per jendela
   │                    1 call perangkum → status, reasoning, rekomendasi
   │  k > 4          → pertahankan 4 jendela teratas menurut skor BM25 terhadap pertanyaan
   ▼
jawaban per pertanyaan ──► dirangkai: II.B.1 = 6 unsur (PASS bila 6/6, di kode),
                            S2 = K1→K4 berhenti di MATCH pertama,
                            lalu output_contract → JSON per TOR
```

Perubahan terhadap dok. 20: perangkum hanya dipanggil bila ada lebih dari satu jendela (±2-5% pertanyaan), bukan selalu.

## 6. Daya komputasi L40 48 GB (perkiraan, belum diukur di GPU)

| Model | Bobot bf16 | KV cache per token | Sisa untuk KV (gpu_memory_utilization 0,9) | Urutan 8.192 token yang bisa jalan bersamaan |
|---|---|---|---|---|
| Qwen2.5-7B | ±15 GB | ±56 KB (28 lapis × 4 KV head × 128 × 2 × 2 byte) | ±25 GB | ±55 |
| Qwen3-8B | ±16 GB | ±144 KB (36 lapis × 8 KV head) | ±23 GB | ±19 |

Satu TOR butuh ±13 call dengan total ±31 ribu token, jadi **semua pertanyaan satu TOR bisa dikirim sekaligus** ke vLLM (batching), dan sisa kapasitas dipakai TOR berikutnya. Inilah cara "memaksimalkan daya komputasi": call per pertanyaan sedikit, call antar-pertanyaan dan antar-TOR berjalan paralel. S2 tetap berurutan per TOR, tetapi berjalan paralel dengan S1.

LoRA 8.192 token, batch 1, gradient checkpointing: perkiraan kasar 25-30 GB untuk 7-8B. Ini harus diukur di GPU (Colab A100 atau L4) sebelum dipastikan.

## 7. Dampak ke dataset (D2-D5)

- Hampir semua baris latih menjadi baris **penilai** dengan konteks sampai 8.192 token. Baris ekstraktor/perangkum alami hanya ±2-5% pertanyaan (v9 malah <1%), jadi perlu ditambah: TOR panjang dipecah paksa dengan B kecil (mis. 2.000-3.000) khusus untuk membuat contoh ekstraktor dan perangkum.
- TOR v9 kurang panjang dibanding TOR asli (p95 13 ribu vs 16,6 ribu token). Keluarga D/E berikutnya perlu lebih banyak `sangat_panjang`.
- Perlu ablation di GPU (M1): jendela 2.000 vs 6.000 pada data smoke, untuk memastikan model 7-8B tidak melewatkan bukti di tengah konteks panjang.

## 8. Keputusan yang perlu disepakati

1. `max_model_len` 8.192 dengan B per pertanyaan seperti §4 (atau cadangan 10.240).
2. Perangkum hanya bila > 1 jendela; maksimal 4 jendela per pertanyaan.
3. Pemetaan luas dipakai (setelah WHO dirapikan), dan usulan ini diteruskan ke tim retrieval.
4. Dua TOR asli dengan ekstraksi rusak (7441.FAE.001, NOCODE-f536...) diekstrak ulang.

## 9. Revisi 2026-11-21: versi sederhana (diputuskan Radis)

Pertanyaan yang butuh lebih dari 1 jendela jarang: 3,8% pada 171 TOR asli (B: II.A.1 6.000, K 6.200, lainnya 7.200), 0,7% pada v9, 0% pada input retrieval terbaru (±2.300 token per query). II.B.2 dan WHO tidak pernah lebih dari 1 jendela, sehingga kasus "risiko dan mitigasi di jendela berbeda" praktis tidak terjadi.

Keputusan: **tanpa ekstraktor, perangkum, atau call konfirmasi**.
- 1 jendela: penilai v8 (seperti sekarang).
- k jendela: penilai v8 yang sama per jendela (ditambah baris "jendela i dari k; bagian lain dinilai terpisah"), lalu kode: saringan bukti (verifier + bab sesuai peta) → operator logika.
- Operator: **OR** untuk 6 unsur 5W+1H, II.B.2, K1-K3 (satu jendela PASS/MATCH cukup); **AND** untuk K4 (MATCH hanya bila semua jendela MATCH); II.A.1 **OR + tanda reviewer** bila ada jendela yang menolak karena pertentangan dengan acuan.
- Call = k, tidak pernah lebih. Model hanya dilatih satu peran (penilai).

Bukti pendukung dari ablation v4 (dok. 22): pada Qwen3-8B B 2.000, 13 dari 50 ketidakcocokan berasal dari perangkum (kandidat dibuang verifier lalu perangkum menjawab tanpa bukti).
