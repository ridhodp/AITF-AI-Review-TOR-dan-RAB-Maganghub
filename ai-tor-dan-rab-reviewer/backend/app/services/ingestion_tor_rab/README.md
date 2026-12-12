# Modul `ingestion_tor_rab` — Kontrak Antar-Tim (Tim 1 → Tim 2)

Paket ini adalah **milik Tim 1**: berisi pembacaan PDF TOR/RAB, pemeriksaan
format (Lapis A), pemecahan dokumen, embedding, dan penyimpanan ke Qdrant.
Kodenya berada di dalam repositori backend agar aplikasi memanggilnya
**in-process**, bukan lewat HTTP.

Kontrak resmi, contoh, dan daftar periksa serah terima: [`docs/api/team-a-extraction.md`](../../../../../docs/api/team-a-extraction.md) (versi 2.0).
Uji keluaran Anda dengan `python scripts/check_extraction.py --tor ... --rab ... --format-check ...` dari folder `backend`.

## Fungsi yang wajib tersedia

Paket ini harus mengekspor tepat dua fungsi publik:

```python
from app.services.ingestion_tor_rab import extract, index
```

### `extract(tor_path: str, rab_path: str) -> dict`

Mengembalikan satu dict:

| Kunci | Tipe | Wajib | Keterangan |
|---|---|---|---|
| `schema_version` | `str` | ya | `"2.0"`; versi mayor harus `2`. |
| `tor` | `list \| None` | ya* | Daftar `{section_title, context}`. |
| `rab` | `dict \| None` | ya* | `{parser_version, metadata, struktur, peringatan}`. |
| `format_check` | `dict \| None` | ya | `{ruleset_version, items, peringatan}`. `None` bila hasil Lapis A tidak tersedia (jalur cadangan). |
| `extraction_path` | `str` | ya | `"team1"` atau `"docling_fallback"`. |
| `warnings` | `list[str]` | ya | Boleh kosong, tetapi harus ada. |

\* Bila salah satu dokumen gagal diekstrak, nilainya `None`, alasannya di `warnings`, dan
exception hanya dilempar jika **kedua** dokumen gagal.

**Kegagalan:** lempar exception. Pemanggil akan menandai Run_Review `gagal`
dan memberi tahu ROCAN. Kegagalan karena isi dokumen (mis.
`TIDAK_DIKENALI`) bukan error sistem: dokumen itu tidak diproses lebih lanjut
dan item terkait diberi `Terjadi Kesalahan pada proses`.

**Bukan tanggung jawab pemanggil:** pemilihan jalur utama vs cadangan
(Docling) sepenuhnya internal modul ini.

### `index(review_request_id: str, extracted: dict) -> dict`

> **Tidak dipanggil backend sejak PRD K-27 (19 Nov 2026).** Review memakai bagian (`blok[]`) hasil
> `extract()` secara langsung, tanpa retrieval TOR/RAB. Stub ini boleh dihapus Tim 1 (PRD OQ-17);
> isi di bawah adalah rencana lama.

Chunk → embed → upsert ke Qdrant collection `tor_rab`.

Mengembalikan `{"collection": "tor_rab", "points_upserted": <int>}`.

Payload wajib per titik: `review_request_id`, `source` (`tor`/`rab`), `page`,
`block_id`, `chunk_index`. Point id deterministik:
`uuid5(NAMESPACE_URL, f"{review_request_id}:{source}:{chunk_index}")`.
Harus **idempoten** — pemanggilan ulang menimpa titik lama.

## Aturan yang tidak boleh dilanggar

- **Jangan** memakai identitas pengguna (NIP, nama, email) di dalam modul ini.
- **Jangan** menulis ke collection `doc_acuan`; collection TOR/RAB adalah
  `tor_rab` (terpisah).
- `peringatan[]` pada keluaran ekstraksi wajib ada walau kosong.
- Nomor halaman adalah halaman **fisik** PDF.
- Tabel dengan `jumlah_kolom_konsisten = false` tidak dipakai untuk keputusan
  otomatis.
- Bagian yang tidak dapat dihasilkan setara oleh jalur cadangan dicatat di
  `peringatan[]`, **bukan dikarang**.

## Dependensi

Semua pustaka Python yang dibutuhkan modul ini wajib dideklarasikan di
[`backend/requirements.txt`](../../../requirements.txt) agar image Docker tetap
reproducible. Saat ini modul masih berupa stub, jadi belum ada dependensi
tambahan.

## Status

- [ ] `extract()` — stub (`NotImplementedError`)
- [ ] `index()` — stub (`NotImplementedError`); tidak dipanggil backend (K-27), boleh dihapus
- [ ] Kesepakatan signature & dependensi final dengan Tim 2 — **Open Question OQ-03**
