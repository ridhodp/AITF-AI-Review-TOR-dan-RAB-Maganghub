Entri LOG.md yang belum terunggah ke Drive (Drive penuh sejak 2026-11-22). Tambahkan ke akhir LOG.md di Drive lalu hapus file ini.

## 2026-11-22 Dataset SFT v8.4 dimulai
- Keputusan Radis: guru cc/claude-sonnet-5-5 (9Router), format v8.4, II.B.2 = risiko + mitigasi, checklist tambahan/parafrase ~30%, target ~12 ribu baris. Hermes menulis TOR sintetis.
- Hermes mode tanpa persetujuan diblokir pengaman sesi; gen_v9.py dijalankan langsung dengan perintah brief Hermes (dataset/v9/BRIEF_HERMES_20261122.md). gen_v9.py kini bisa memilih model lewat V9_MODEL.
- Kode baru: 04-llm/src/prompt_v84.py (perakit + verifier v8.4, termasuk cek isi bukti ada di teks), 04-llm/src/build_sft_v84.py (jobs -> teach -> final). Jendela 2000 token; gaya input peta + ret (40%); parafrase 30%; 3 checklist tambahan per TOR, 3 checklist ditahan untuk test; Presidio per dokumen.
- Gerbang: verifier + 1 ULANG; label v9 harus cocok (gabungan OR jendela); TOR asli/checklist tambahan tanya dua kali harus sepakat; dedup; PASS train maks 60%; split per keluarga (test 10%, val 5%).
- Uji 2 TOR (41 baris): 41/41 lolos verifier percobaan pertama, tanya dua kali 100% sepakat, 1 baris beda label (WHY gaya ret) dibuang gerbang.
- Koneksi internet putus sore hari; semua proses dihentikan.

## 2026-11-23 Dataset SFT v8.4 berlanjut, dijeda sampai malam
- cc/claude-sonnet-5-5 jalan untuk jawaban guru, tetapi menulis TOR panjang selalu 503 setelah 250-500 detik. cx/gpt-5.6-terra berhasil menulis 1 TOR (V9-E0001, 5.405 kata, 454 detik). nvidia/* 410; ugm/btd/*, aibridge/*, cx/gpt-6-sol 503.
- Dijeda atas permintaan Radis. Posisi: 228 TOR v9, 724/7.540 jawaban guru, 385 baris siap (41 TOR; train 317, val 42, test 26; S1 PASS:NOT_PASS 63:37; Presidio sisa 0).
- Drive penuh (34,6/15 GiB): LOG, dataset, dan notebook hasil (v3 JupyterHub, e2e-topk-local, out-corpus, out-topk) menunggu ruang. Path lokal di notebook lama diganti "~" sebelum unggah.
