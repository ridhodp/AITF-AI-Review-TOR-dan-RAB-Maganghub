# Setup Colab: Eksperimen input berstruktur retrieval di L4

## Environment

| Komponen | Nilai |
|---|---|
| Platform | Google Colab berbayar |
| GPU | NVIDIA L4 (sekitar 22 GB VRAM) |
| Model | `Qwen/Qwen2.5-3B-Instruct`, `bf16` |
| Paket | `transformers>=4.56`, `accelerate`, dipasang oleh sel pertama |
| Secret | `HF_TOKEN` di Colab Secrets |

Versi yang benar-benar terpakai tercatat di `environment.json`.

## Persiapan

1. Buat folder `aitf_tor_experiment` di **My Drive**.
2. Unggah `tor_experiment_input.zip` terbaru dari `04-llm/outputs/` ke folder itu dan timpa file lama.
3. Di [Colab](https://colab.research.google.com), buka **File > Upload notebook** dan pilih `experiment_tor_full_vs_topk.ipynb`.
4. Buka **Runtime > Change runtime type** dan pilih GPU **L4**.
5. Klik ikon kunci **Secrets**, tambahkan `HF_TOKEN`, lalu aktifkan **Notebook access**. Jangan menulis token di sel notebook.

## Menjalankan

1. Pilih **Runtime > Run all** dan izinkan akses Google Drive. `MAX_DOCS = 1` menjalankan 1 dokumen, 11 pertanyaan.
2. Pastikan output menampilkan GPU L4, `HF_TOKEN terpasang: True`, 1 nama dokumen, dan tidak ada `EVIDENCE_NOT_RETRIEVED`.
3. Run berhenti di sel terakhir dengan pesan `Isi REVIEWER`. Isi namamu, jalankan sel itu, nilai setiap pertanyaan, lalu klik **Selesai**.
4. Kirim `aitf_tor_experiment/tor_experiment_v8_output.zip` dari Drive.
5. Pilih **Runtime > Disconnect and delete runtime** supaya compute unit berhenti terpakai.

Bila runtime terputus, jalankan semua sel lagi. `results.jsonl` tersimpan di Drive sehingga pertanyaan yang selesai tidak diulang. Untuk mengulang dari awal, ganti nama folder `tor_experiment_v8_output`.

## Output

| File | Isi |
|---|---|
| `environment.json` | GPU, versi paket, model, dan konfigurasi |
| `results.jsonl` | Jawaban mentah, percobaan, perbaikan ID, latency, token, dan VRAM per pertanyaan |
| `summary.json` | Semua metrik, termasuk akurasi status saja |
| `metrics.csv` | Ringkasan satu baris |
| `human_review.jsonl` | Penilaian manusia per pertanyaan |
| `human_review_summary.json` | Perbandingan manusia dengan model dan silver |

## Batasan

- Label adalah silver dari model guru dan dibuat dengan pertanyaan lama, jadi belum menjadi acuan final.
- Input berasal dari `04-llm/src/tor_extract.py`, lalu selalu diambil Top-5 chunk oleh `04-llm/src/tor_rank.py` (BM25 + bonus section), jadi hasilnya bukan kinerja retriever produksi.
- Ekstraktor baru diuji pada TOR 7657. Jadwal hasil ekstraksi sudah dicek dengan tampilan halaman PDF.
- Acuan GEN-II.A.1 berasal dari `04-llm/experiments/reference_ii_a1.v1.json`, yaitu potongan 8 Klaster PKPN, SBPI, Direktif, dan Renstra. Teks PKPN dan SBPI berasal dari OCR.
- Acuan K1-K3 masih definisi Kepmen, dan 5W+1H serta II.B.2 dinilai dari rubrik. Keduanya menunggu keputusan final.
- K4 tidak ditanyakan ke model. Kategori 4 diberikan bila K1, K2, dan K3 semuanya NOT_MATCH.
- Presidio belum terpasang. Teks TOR berasal dari bundle yang sudah dimasking.
