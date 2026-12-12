# Data yang dipindah ke Drive (2026-11-25)

Disk laptop penuh, jadi folder dataset di bawah ini dihapus dari laptop **setelah** disinkronkan dan dicocokkan (`rclone check`) dengan Google Drive.
Untuk bekerja dengan data ini, ambil dari Drive (jangan membuat ulang).

Root Drive AITF: https://drive.google.com/drive/folders/1clkTFk-y6PUbWni3XMCgRlCe41ZB3AYF
rclone: `gdrive:` dengan `--drive-root-folder-id=1clkTFk-y6PUbWni3XMCgRlCe41ZB3AYF`

| Folder lokal (dihapus) | Di Drive | Isi |
|---|---|---|
| `dataset/sft_v84_all/` | `01-data/sft_v84_all/` (folder id 1NWwtnIpj9tUxfBPuHXDBqi3AIidR4grf) | **Data SFT final**: train 11.000 / val 710 / test 1.589 = 13.299 baris. Gabungan v84 asli + v84 perturb + v84b + v84c, dedup prompt user (2.475 dibuang), prompt sama label beda dibuang (229), split per keluarga TOR (390 keluarga, 439 TOR), tanpa augmentasi. Meta tambahan: `ronde` (v84/v84b/v84c), `asal` (asli/perturb). |
| `dataset/sft_v84/` | `01-data/sft_v84/` | Ronde v84 (guru cc/claude-sonnet-5-5): jobs.jsonl, raw.jsonl, train/val/test (5.183), `perturb/` (1.105 baris, bukti dihapus -> tidak lolos), `augment/` (10.480 baris, **tidak dipakai**: augmentasi dilarang). |
| `dataset/sft_v84b/` | `01-data/sft_v84b/` | Ronde v84b: RET_ONLY (retrieval Top-5), S1 saja, guru Haiku 4.5 + UGM BTD worker, final NO_BALANCE=1 (4.444 baris). |
| `dataset/sft_v84c/` | `01-data/sft_v84c/` | Ronde v84c: peta bab + parafrase, NO_S2, guru Haiku 4.5 + UGM BTD worker, final NO_BALANCE=1 (5.271 baris). |

Ambil kembali bila perlu:
```bash
rclone copy "gdrive:01-data/sft_v84_all" dataset/sft_v84_all --drive-root-folder-id=1clkTFk-y6PUbWni3XMCgRlCe41ZB3AYF
```

| (tidak pernah lokal) | `01-data/sft_v84_all_bersih/` | sft_v84_all dikurangi 254 baris perturb berlabel salah (ditolak 2 agent 9Router): train 10.808 / val 685 / test 1.552 = 13.045. Audit: `01-data/sft_v84_all/audit/AUDIT_BAHASA.md`. |
| (tidak pernah lokal) | `01-data/sft_v84_all_bersih2/` | sft_v84_all dikurangi perturb salah (254), konflik label lintas ronde (179), bahasa asing (14); 40 typo diperbaiki: train 10.648 / val 677 / test 1.527 = 12.852. Dipakai EXP_02. |
| (tidak pernah lokal) | `01-data/sft_v84_all_bersih3/` | **Data default berikutnya** (disetujui Radis 25-11). bersih2 + tag MASKED dirapikan, evidence->bukti, placeholder Pak Badar dihapus, typo/kata asing diperbaiki; dibuang jawaban R* tanpa R (182), janggal (95), kontradiksi (36) menurut >=2 dari 3 model 9Router (BTD, GPT, Claude): train 10.394 / val 660 / test 1.491 = 12.545. Lihat `LAPORAN.md`. Salinan identik: `sft_v84_all_bersih3_kandidat/`. |

## Konteks terkait (untuk sesi berikutnya)
- Notebook training terbaru: Drive `02-notebooks/AITF_LLM_v10_qwen8b.ipynb` (generator lokal `04-llm/notebooks/make_v10.py`). Membaca `MyDrive/AITF/01-data/sft_v84_all`, menulis ke `MyDrive/AITF_train/eksperimen/EXP_NN_qwen3-8b_sft/{input,output,gambar}` + `daftar_eksperimen.csv`.
- EXP_01 (25-11, selesai 15.32 WIB): Colab L4, QLoRA 4-bit Qwen3-8B, 3.562 baris latih. TEST: S1 bal acc 81,0%, recall tidak lolos 69,7%, S2 63,3%, verifier 97,4% (zero-shot 64,2% / 32,7% / 40,0%). Adapter: `MyDrive/AITF_train/eksperimen/EXP_01_qwen3-8b_sft/output/utama/adapter`; notebook ber-output `AITF_LLM_v10_run_L4_eval.ipynb`.
- EXP_02 (25-26/11): Colab A100 bf16, data bersih2, 10.420 baris latih, tanpa ablation. VM dua kali hilang (Colab mematikan VM bila tidak ada koneksi klien ~20 menit); dilanjutkan dari checkpoint-200 lalu checkpoint-300, notebook ber-output `AITF_LLM_v10_run_A100_EXP02_lanjut2.ipynb`. Selesai 26-11 00.23. TEST (1.527): S1 bal acc 88,5% (CI 86,6–90,6), recall tidak lolos 83,4%, bukti F1 88,2%, S2 58,6%, verifier 98,7%; EXP_01 pada test yang sama 84,3% / 77,0%. Terlemah: II.B.1-WHY 68%, WHAT 73%. Adapter: `EXP_02_qwen3-8b_sft/output/utama/adapter`.
- Notebook `02-notebooks/AITF_LLM_v10_qwen8b.ipynb` sekarang versi bersih3 (md5 afd21cc3…); versi EXP_02 di `02-notebooks/arsip/`.
- Temuan terbuka: (1) teks "(Sementara, menunggu rubrik Pak Badar.)" terbawa di syarat II.B.2 pada 385 baris dan di `04-kontrak/checklist_v1.json`; rubrik II.B.2 (risiko+mitigasi vs +penyebab/dampak) belum dikonfirmasi. (2) Keputusan dok. 21 §9: penilai per jendela + operator OR (tanpa perangkum); jendela v8.4 = 2.000 token sehingga HOW/WHAT/WHEN 16-21% multi-jendela; pengecekan kasus bukti terpecah antar jendela lewat 9Router belum selesai (skrip di scratchpad sesi, gagal karena disk penuh).
- Riwayat lengkap: Drive `LOG.md` dan `02-notebooks/CHANGELOG.md`.
