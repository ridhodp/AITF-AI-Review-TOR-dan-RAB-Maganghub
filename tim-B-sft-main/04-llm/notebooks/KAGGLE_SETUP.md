# Setup Kaggle — AITF Demo Screening

## 1. Yang sudah tersedia di Kaggle

| Item | Lokasi |
|---|---|
| Notebook | <https://www.kaggle.com/code/raissamarva/aitf-demo-screening-dummy> |
| Dataset korpus (privat) | <https://www.kaggle.com/datasets/raissamarva/aitf-screening-corpus> |
| Output contoh | `/kaggle/working/aitf-demo-output/screening1.json`, `screening2.json` |

Dataset sudah terpasang di notebook (`dataset_sources`). Tidak perlu upload ulang.

## 2. Isi dataset

```text
chunks.jsonl      10.014 chunk  (TOR 11, RAB 241, REFERENCE 9.762)
checklist.json    6 kriteria Screening 1, 12 pertanyaan Screening 2
manifest.json     asal dokumen, jumlah block/chunk
```

Sumber: TOR masked (pilot), 10 RAB masked, PMK 41/2026, delapan kluster PKPN,
Lampiran Renstra, draft Kepmen, SBM 2026, Kode Akun Standar.
RPJMN dan RKP dikecualikan sesuai arahan biro perencanaan.

Catatan: `8 kluster program kerja prioritas nasional.pdf` adalah PDF hasil pindai,
sehingga tidak menghasilkan chunk teks. Perlu OCR bila isinya mau dipakai.

## 3. Menjalankan dengan Qwen

Notebook saat ini `RUN_QWEN = False`, jadi memakai `DummyModel` deterministik.
Hasil dummy bukan keputusan substantif; hanya membuktikan alur dan verifier bekerja.

Untuk model asli:

1. Terima lisensi <https://huggingface.co/Qwen/Qwen2.5-3B-Instruct>.
2. Buat token `read` di <https://huggingface.co/settings/tokens>.
3. Notebook → **Add-ons → Secrets → Add a new secret**:
   ```text
   Label: HF_TOKEN
   Value: hf_xxxxxxxxxxxxxxxxxxxx
   ```
   Centang agar secret aktif untuk notebook ini.
4. Panel kanan → **Accelerator: GPU T4 x2**, **Internet: On**.
5. Di cell konfigurasi, ubah:
   ```python
   RUN_QWEN = True
   ```
6. **Run All**.

Token dibaca dari `UserSecretsClient().get_secret('HF_TOKEN')`, fallback
`os.environ['HF_TOKEN']`. Tidak pernah ditulis ke notebook atau output.

Saat `RUN_QWEN=True`, cell dependensi memasang `transformers`, `accelerate`,
`bitsandbytes`, `huggingface_hub`, `sentence-transformers`, dan retrieval
memakai embedding `intfloat/multilingual-e5-small` alih-alih BM25.

## 4. Menjalankan lokal

```bash
cd /path/ke/aitf
PYTHONPATH=04-llm:04-llm/src python3 -m unittest discover -s 04-llm/tests
```

Untuk eksekusi notebook tanpa Kaggle, set `USE_REAL_DATA = False` (dummy) atau
arahkan `DATA_DIR` ke hasil `04-llm/kaggle/build_corpus.py`.

## 5. Membangun ulang

```bash
python3 04-llm/kaggle/build_corpus.py   --out /tmp/aitf-corpus
python3 04-llm/kaggle/build_checklist.py --out /tmp/aitf-corpus
python3 04-llm/kaggle/build_notebook.py           # demo_screening.ipynb
python3 04-llm/src/build_kaggle_notebook.py       # demo_screening_kaggle.ipynb
```

`build_kaggle_notebook.py` menulis modul `src/` inline ke dalam notebook, jadi
notebook Kaggle tetap mandiri.

Mengunggah ulang dataset:

```bash
kaggle datasets version -p /tmp/aitf-dataset -m "pesan" --dir-mode zip
```

## 6. Status run terakhir (Kaggle, data nyata, model dummy)

```text
Screening 1
II.A.1   INSUFFICIENT_EVIDENCE   cites=1
II.C.1   PASS                    cites=1
II.C.2   INSUFFICIENT_EVIDENCE   cites=1
IV.A.1   INSUFFICIENT_EVIDENCE   cites=1
IV.B.1   INSUFFICIENT_EVIDENCE   cites=0
IV.C.1   INSUFFICIENT_EVIDENCE   cites=0

Screening 2
recommended_category = 1
category_basis       = C01-Q2: MATCH
evaluated            = C01-Q2, C02-Q2, C03-Q2
```

`INSUFFICIENT_EVIDENCE` di sini berasal dari `DummyModel` yang hanya mengutip
potongan pertama per channel; bukan kegagalan sistem. `IV.B.1` dan `IV.C.1`
tidak menemukan chunk RAB yang cocok dengan kata kunci BM25. Dengan Qwen dan
retrieval embedding, hasil ini akan berbeda.

Yang penting: `INSUFFICIENT_EVIDENCE` **tidak** memicu fallback Kategori 4, dan
`technical_status` tetap kosong karena tidak ada kegagalan teknis.

## 7. Ganti ke layanan produksi

- `CorpusRetrievalAdapter` → Top-K TOR/reference service.
- `ChecklistDatabaseAdapter` → PostgreSQL.

Interface: `04-llm/src/adapter.py`. Hasil selalu
`candidate_only=True`, `human_review_required=True`.
