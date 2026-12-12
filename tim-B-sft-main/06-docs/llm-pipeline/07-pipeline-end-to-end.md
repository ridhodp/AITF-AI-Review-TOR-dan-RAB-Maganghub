# Pipeline End-to-End — Screening 1 & 2

Terakhir diperbarui: 2026-10-26

Dokumen ini menjelaskan pipeline yang **sudah berjalan** di `04-llm/` dan
notebook Kaggle, serta batas antara bagian demo dan bagian produksi.

Label status mengikuti `06-docs/README.md`: `IMPLEMENTED`, `PROPOSED`,
`NEEDS AGREEMENT`. Label tambahan `DEMO-ONLY` berarti berjalan, tetapi hanya
pengganti sementara untuk layanan tim lain.

## 1. Gambaran umum

```text
01-source-data
  TOR masked, RAB masked, dokumen acuan, checklist XLSX
        │
        ▼
[A] Build korpus                         DEMO-ONLY
  04-llm/kaggle/build_corpus.py   → chunks.jsonl, manifest.json
  04-llm/kaggle/build_checklist.py → checklist.json
        │
        ▼
[B] Dataset Kaggle privat                IMPLEMENTED
  raissamarva/aitf-screening-corpus
        │
        ▼
[C] Retrieval                            DEMO-ONLY
  CorpusRetrievalAdapter: BM25 (default) / e5-small (mode Qwen)
  channel: TOR, REFERENCE, RAB
        │
        ▼
[D] Checklist                            DEMO-ONLY
  ChecklistDatabaseAdapter (pengganti PostgreSQL)
        │
        ▼
[E] Rakit input per kriteria             IMPLEMENTED
  screening._build_input → LLMInput (aitf.llm-input.v1)
        │
        ▼
[F] Prompt                               IMPLEMENTED
  prompts.build_screening1_prompt / build_screening2_prompt
        │
        ▼
[G] Model                                IMPLEMENTED
  QwenModel (Qwen2.5-3B-Instruct, 4-bit) atau DummyModel
        │
        ▼
[H] Parse + verifier                     IMPLEMENTED
  S1: notebook_v2.core.run_attempts → verify (retry 1x)
  S2: parse_json → validate_screening2_question_result
        │
        ▼
[I] Orkestrasi                           IMPLEMENTED
  S1: 6 kriteria independen
  S2: kelompok kategori berurutan, short-circuit saat MATCH
        │
        ▼
[J] Serialisasi + export                 IMPLEMENTED
  envelope.screening1_to_dict / screening2_to_dict
  → screening1.json, screening2.json
        │
        ▼
ROCAN (keputusan final manusia)          di luar scope Tim LLM
```

## 2. Tahap per tahap

### [A] Build korpus — `DEMO-ONLY`

Script: `04-llm/kaggle/build_corpus.py`

| Item | Nilai |
|---|---|
| Ekstraksi PDF | `pypdf`, per halaman |
| Ekstraksi DOCX | `python-docx`, paragraf + baris tabel |
| Ekstraksi XLSX | `openpyxl`, per baris |
| Chunk | 180 kata, overlap 30, potong di akhir kalimat bila bisa |
| `document_id` | `DOC-` + 12 karakter SHA-1 path relatif |
| `role` | `TOR`, `RAB`, `REFERENCE` (dari folder asal) |
| `authority` | `object` untuk TOR/RAB, `final` untuk acuan |

Dokumen yang masuk:

| Role | Dokumen | Chunk |
|---|---|---:|
| TOR | `tor/masked/HASILv4MASK.pdf` | 11 |
| RAB | 10 file `rab/masked/*.pdf` | 241 |
| REFERENCE | PMK 41/2026, Lampiran 1 Renstra (XLSX), draft Kepmen v2, SBM 2026, Kode Akun Standar | 9.762 |
| REFERENCE | `8 kluster program kerja prioritas nasional.pdf` | 0 (PDF pindaian) |

RPJMN dan RKP sengaja dikecualikan.

Ini **bukan** ingestion produksi. Ingestion produksi milik repo
`ingestion-data-acuan` (Docling → Qdrant).

### [A'] Build checklist — `IMPLEMENTED`

Script: `04-llm/kaggle/build_checklist.py`
Sumber: `01-source-data/checklist/Checklist Reviu Analisis (1).xlsx`

Screening 1 (sheet `Screening satu`):

| ID | Pertanyaan | `required_roles` |
|---|---|---|
| `II.A.1` | Selaras dengan PN/RPJMN/RKP/PKPN/Renstra/Direktif? | TOR, REFERENCE |
| `II.C.1` | Penjelasan RO dalam 5W+1H | TOR |
| `II.C.2` | Manajemen risiko + mitigasi | TOR, REFERENCE |
| `IV.A.1` | RAB menjelaskan kebutuhan anggaran TOR | TOR, RAB |
| `IV.B.1` | Kodefikasi sesuai BAS | RAB, REFERENCE |
| `IV.C.1` | Harga satuan ≤ SBM | RAB, REFERENCE |

Screening 2 (sheet `Screening 2`): 12 pertanyaan, `required_roles = [TOR]`.

| Kategori | Query ID |
|---|---|
| 1 | `C01-Q2`, `C02-Q2`, `C03-Q2` |
| 2 | `C04-Q2` … `C10-Q2` |
| 3 | `C11-Q2` |
| 4 | `C12-Q2` |

ID `C04-Q2` mengikuti checklist; label lama `C04-Q3` di ground truth diganti.

### [B] Dataset Kaggle — `IMPLEMENTED`

```text
raissamarva/aitf-screening-corpus  (privat)
├── chunks.jsonl     ~11 MB
├── checklist.json
└── manifest.json
```

Dipasang ke notebook lewat `dataset_sources`. Path di kernel:
`/kaggle/input/aitf-screening-corpus/`.

### [C] Retrieval — `DEMO-ONLY`

Modul: `04-llm/src/corpus.py`

| Channel | Method | Top-K default | Isi |
|---|---|---:|---|
| TOR | `search_tor` | 5 | chunk role `TOR` |
| REFERENCE | `search_reference` | 6 | chunk role `REFERENCE` |
| RAB | `search_rab` | 4 | chunk role `RAB` |

- `RUN_QWEN=False`: BM25 (tokenizer sederhana + stopword Indonesia).
- `RUN_QWEN=True`: `intfloat/multilingual-e5-small`, prefix `query:` / `passage:`.
- Channel RAB hanya dipanggil bila `required_roles` memuat `RAB`.
- Query = teks pertanyaan checklist.

Interface produksi tetap `RetrievalAdapter` di `04-llm/src/adapter.py`.

### [D] Checklist adapter — `DEMO-ONLY`

`ChecklistDatabaseAdapter` mengembalikan `CriterionSpec` dari `checklist.json`.
`get_rab_items` dan `get_rule_results` masih kosong; RAB terstruktur dan hasil
rule SBM/BAS akan datang dari PostgreSQL.

### [E] Rakit input — `IMPLEMENTED`

`screening._build_input` menghasilkan `LLMInput`:

```text
review, criterion, tor[], reference[] (+RAB chunk), rab_items[], rule_results[],
allowed_evidence_ids[]
```

Field ground truth (`answer`, `klaim`, `is_evidence`, metrik retrieval) tidak
pernah ada di `LLMInput`. Diuji di `test_schemas.test_envelope_excludes_ground_truth`.

### [F] Prompt — `IMPLEMENTED`

Modul: `04-llm/src/prompts.py`

- Satu kriteria per prompt.
- Evidence ditulis sebagai blok `[evidence_id] role=... source=... location=...`.
- S1 meminta JSON: `status ∈ {PASS, NOT_PASS, INSUFFICIENT_EVIDENCE}`,
  `analysis`, `reason`, `recommendation`, `evidence_ids`, `quotes`, `confidence`.
- S2 meminta JSON: `status ∈ {MATCH, NO_MATCH, INSUFFICIENT_EVIDENCE}`,
  `reason`, `citations`, `confidence`.
- Daftar `evidence_id` yang boleh dipakai dicantumkan eksplisit.

### [G] Model — `IMPLEMENTED`

| Mode | Kelas | Butuh |
|---|---|---|
| Dummy | `DummyModel` (cell notebook) | tidak ada |
| Qwen | `src.model.QwenModel` | GPU, `HF_TOKEN`, lisensi diterima |

Konfigurasi (`04-llm/src/config.py`):

```text
model_name      Qwen/Qwen2.5-3B-Instruct
load_in_4bit    True (nf4, fp16 compute)
max_new_tokens  650
do_sample       False
max_retries     1
min_confidence  0.6
```

`HF_TOKEN` dibaca dari Kaggle Secret, lalu environment. Tidak pernah dicetak.

`DummyModel` mengutip 25 kata pertama dari evidence nyata per channel yang
diminta. Hasilnya bukan keputusan; hanya menguji alur dan verifier.

### [H] Verifier — `IMPLEMENTED`

Screening 1 (`notebook_v2/core.verify`):

- `case_id`, `criterion_id` cocok
- status valid; `NOT_PASS` wajib punya rekomendasi
- `confidence` angka 0–1
- `evidence_ids` ⊆ evidence yang diberikan
- tiap quote harus substring exact evidence (normalisasi spasi/NFC), ≤ 40 kata
- `PASS`/`NOT_PASS` wajib punya quote grounded untuk **setiap** `required_roles`
- sumber `inapplicable` ditolak; `draft` dan applicability belum jelas → warning

Gagal → retry 1x dengan feedback. Tetap gagal → `technical_status = VERIFICATION_FAILED`, `status` kosong.

Screening 2 (`schemas.validate_screening2_question_result`):

- `query_id`, `criterion_id` cocok, status valid, confidence 0–1
- citation harus ada di evidence dan quote exact, ≤ 40 kata
- `MATCH` tanpa citation → `MATCH_WITHOUT_CITATION`

Gagal → `status = INSUFFICIENT_EVIDENCE`, `technical_status = VERIFICATION_FAILED`.
Error parse → `PARSE_FAILED`; error lain → `MODEL_ERROR`.

### [I] Orkestrasi — `IMPLEMENTED`

Screening 1 (`run_screening1`): enam kriteria dievaluasi independen.

Screening 2 (`run_screening2`):

```text
for kategori in 1..4:
    evaluasi semua pertanyaan di kelompok
    ada MATCH?              → recommended_category = kategori, berhenti
    ada INSUFFICIENT?       → has_insufficient = True, lanjut
selesai tanpa MATCH:
    has_insufficient False  → kategori 4 (fallback)
    has_insufficient True   → kategori 0 (perlu reviu manusia)
```

Kegagalan retrieval/model tidak pernah memaksa Kategori 4.

### [J] Output — `IMPLEMENTED`

```text
/kaggle/working/aitf-demo-output/screening1.json   array 6 hasil
/kaggle/working/aitf-demo-output/screening2.json   1 objek
```

Semua hasil membawa `candidate_only: true`, `human_review_required: true`.

| Kombinasi | Arti |
|---|---|
| `status` terisi, `technical_status` kosong | hasil substantif kandidat |
| `status` kosong, `technical_status` terisi (S1) | kegagalan teknis |
| `status=INSUFFICIENT_EVIDENCE`, `technical_status` terisi (S2) | kegagalan teknis |
| `status=INSUFFICIENT_EVIDENCE`, `technical_status` kosong | evidence memang kurang |

## 3. Peta file

```text
04-llm/
├── src/
│   ├── config.py               LLMConfig
│   ├── schemas.py              dataclass + validator
│   ├── adapter.py              interface Retrieval/Database + stub
│   ├── corpus.py               BM25/embedding + adapter korpus      DEMO-ONLY
│   ├── prompts.py              prompt S1/S2
│   ├── model.py                QwenModel
│   ├── screening.py            run_screening1, run_screening2
│   ├── envelope.py             serialisasi input/output
│   ├── notebook_v2/core.py     parse_json, verify, run_attempts
│   └── build_kaggle_notebook.py
├── kaggle/
│   ├── build_corpus.py                                              DEMO-ONLY
│   ├── build_checklist.py
│   └── build_notebook.py       generator demo_screening.ipynb
├── notebooks/
│   ├── demo_screening.ipynb          notebook tipis (lokal)
│   ├── demo_screening_kaggle.ipynb   + modul inline (Kaggle)
│   └── KAGGLE_SETUP.md
├── contracts/                  JSON Schema + contoh
└── tests/                      68 test
```

## 4. Cara menjalankan

Test:

```bash
cd /Users/rpurusa/Downloads/aitf
PYTHONPATH=04-llm:04-llm/src python3 -m unittest discover -s 04-llm/tests
```

Build ulang setelah mengubah `src/` atau sel notebook:

```bash
python3 04-llm/kaggle/build_notebook.py
python3 04-llm/src/build_kaggle_notebook.py
```

Build ulang korpus (butuh `pypdf`, `openpyxl`, `python-docx`):

```bash
python3 04-llm/kaggle/build_corpus.py    --out <dir>
python3 04-llm/kaggle/build_checklist.py --out <dir>
kaggle datasets version -p <dir> -m "pesan" --dir-mode zip
```

Run di Kaggle: lihat `04-llm/notebooks/KAGGLE_SETUP.md`.

## 5. Yang harus diganti untuk produksi

| Demo | Pengganti produksi | Owner |
|---|---|---|
| `build_corpus.py` | Docling ingestion → Qdrant | Tim ingestion |
| `CorpusRetrievalAdapter` | Top-K TOR/reference API | Tim retrieval |
| `ChecklistDatabaseAdapter` | PostgreSQL checklist | Backend |
| `get_rab_items` kosong | RAB terstruktur dari PostgreSQL | Backend |
| `get_rule_results` kosong | Rule SBM/BAS deterministik | Backend/rule |
| `DummyModel` | `QwenModel` di GPU | Tim LLM |
| export JSON | simpan ke DB + ROCAN | Backend |

Selama interface `RetrievalAdapter` dan `DatabaseAdapter` dipenuhi,
`screening.py`, `prompts.py`, dan verifier tidak perlu diubah.
