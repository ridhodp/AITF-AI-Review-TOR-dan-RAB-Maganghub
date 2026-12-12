"""Tahapan penilaian review (milik Tim 2).

Paket ini mengelompokkan logika *penilaian* terpisah dari ekstraksi (milik
Tim 1) dan dari orkestrasi pipeline.

Tiga kelompok penilaian sesuai `docs/prd.md` dan design:

- `format.py`       — review format/kelengkapan: memetakan hasil Lapis A (dari
                      modul `ingestion_tor_rab`) menjadi item checklist format.
- `substansi.py`    — review substansi: penilaian berbasis LLM + dokumen acuan,
                      dengan validasi kutipan.
- `kategorisasi.py` — Screening 2: rekomendasi kategori dari katalog aktif dibandingkan
                      dengan klaim Satker.

Tahap lain pada pipeline (sectioning, retrieval, aggregation, orchestrator)
akan ditambahkan saat task 17.x dikerjakan; lihat
`.kiro/specs/tor-rab-review-system/design.md`.

Format dan substansi masih berupa stub. Kategorisasi membutuhkan data TOR dan layanan model.
"""

__all__: list[str] = []
