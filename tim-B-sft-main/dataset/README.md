# Dataset TOR Screening v1

200 TOR x 11 pertanyaan = 2.200 baris SFT untuk Screening 1 (8 pertanyaan) dan Screening 2 (3 kategori).

## File

| File | Isi |
|---|---|
| `tor_screening.v1.jsonl` | Dataset lengkap dengan metadata: `id`, `document_id`, `base_doc_id`, `split`, `item`, `label`, `synthetic`, `scenario`, `evidence_status`, `teacher_model`, `messages`. |
| `train.jsonl`, `val.jsonl`, `test.jsonl` | Hanya `messages` (system, user, assistant), siap untuk trainer chat SFT. |
| `stats.json` | Jumlah baris, sebaran label per split, skenario, model guru, daftar dokumen val dan test. |
| `teacher_conflicts.jsonl` | Jawaban guru yang berbeda dari label skenario sintetis. Tidak dipaksa. |
| `presidio_report.md` | Gerbang 3: recall masking pada data palsu. |
| `extraction_audit.md` | Gerbang 2: audit jadwal 10 PDF. |
| `inventory.csv`, `pairing_review.csv`, `split.json` | Inventaris, pasangan lintas tahun, dan split per dokumen. |

## Alur

1. `scripts/inventory.py`, `scripts/pair_base.py`: dedup SHA-256 dan shingle, `base_doc_id` dari kode RO pendek atau kemiripan teks.
2. `scripts/extract_all.py`: `04-llm/src/tor_extract.py` pada 171 TOR. NIP 18 digit diganti `[NIP_n]`.
3. `split.json`: val 15 dan test 20 dokumen asli tanpa pasangan lintas tahun, sisanya train.
4. `scripts/synth.py`: 29 TOR sintetis dari train, 11 skenario, tiap sumber dipakai paling banyak 2 kali.
5. `scripts/pii_mask.py`: Presidio dengan recognizer NIP, telepon, email, dan nama berkonteks penanda tangan.
6. `scripts/build_inputs.py`: chunk, Top-5 BM25 + bonus section, masking, `retrieval_adapter.build_case`, `build_messages`.
7. `scripts/teacher.py`: model guru lewat 9Router lokal, jawaban wajib lolos `verify`, kesalahan dikirim balik untuk diperbaiki.
8. `scripts/assemble.py`, `scripts/validate_dataset.py`.

Menjalankan ulang: langkah 5-6 butuh venv dengan `presidio-analyzer`, `presidio-anonymizer`, `xx_ent_wiki_sm`.

## Batasan

- Label berasal dari model guru, belum dari manusia. Val dan test perlu dinilai manusia sebelum dipakai sebagai patokan.
- Sekitar 13% baris jadwal `jadwal tidak terbaca` (sel hijau penuh, tanda `x`, header di halaman lain).
- Evidence Top-5 memakai BM25, bukan retriever produksi. Lihat `evidence_status` (`PARTIAL`, `EVIDENCE_NOT_RETRIEVED`).
- Nama orang dimasking dengan pola konteks, bukan NER umum. Nama di luar konteks tanda tangan bisa lolos.
- Peta placeholder tidak disimpan.
