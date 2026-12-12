"""Modul ingestion TOR/RAB milik Tim 1 (in-repo).

Modul ini adalah **kontrak antar-tim**: aplikasi Tim 2 meng-`import` fungsi di
sini dan memanggilnya langsung di dalam proses worker (bukan HTTP). Isi logika
ekstraksi, chunking, dan pemilihan jalur cadangan dikerjakan oleh Tim 1.

Fungsi publik:
    extract(tor_path, rab_path) -> dict
    index(review_request_id, extracted) -> dict

Lihat `README.md` pada paket ini untuk kontrak lengkap, dan
`docs/api/contract.md` bagian 4 untuk kontrak resmi.
"""

from app.services.ingestion_tor_rab.contract import extract, index

__all__ = ["extract", "index"]
