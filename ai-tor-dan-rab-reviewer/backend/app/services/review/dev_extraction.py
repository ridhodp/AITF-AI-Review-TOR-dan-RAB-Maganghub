"""Hasil ekstraksi dari berkas JSON, untuk menguji pipeline selama modul ekstraksi Tim A belum terisi.

HANYA UNTUK UJI dan dimatikan secara bawaan (``DEV_EXTRACTION_DIR`` kosong). PDF yang diunggah tidak dibaca: hasilnya diambil
dari folder berkas, sehingga seluruh alur dapat dijalankan dengan TOR dan RAB contoh (misalnya keluaran Tim A yang sudah ada).

Isi folder: ``tor.json``, ``rab.json``, dan (opsional) ``format_check.json`` (``format-check.json`` juga diterima); nama ``*.example.json`` juga diterima, jadi
``docs/api/examples/team-a`` bisa langsung dipakai. Sub-folder bernama sama dengan nama berkas TOR (tanpa ``.pdf``)
diutamakan, sehingga beberapa TOR contoh dapat diuji bergantian tanpa mengganti berkas.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

WARNING = "Hasil ekstraksi diambil dari berkas uji (DEV_EXTRACTION_DIR), bukan dari PDF yang diunggah"


def _find(directory: Path, name: str) -> Path | None:
    for variant in dict.fromkeys((name, name.replace("_", "-"))):
        for candidate in (f"{variant}.json", f"{variant}.example.json"):
            if (directory / candidate).is_file():
                return directory / candidate
    return None


def extract_from_fixtures(root: str, tor_filename: str | None = None) -> dict[str, Any]:
    base = Path(root)
    stem = Path(tor_filename).stem if tor_filename else ""
    directory = base / stem if stem and (base / stem).is_dir() else base
    tor, rab, format_check = (_find(directory, name) for name in ("tor", "rab", "format_check"))
    if tor is None and rab is None:
        raise FileNotFoundError(f"Tidak ada tor.json atau rab.json di {directory}")
    load = lambda path: None if path is None else json.loads(path.read_text(encoding="utf-8"))  # noqa: E731
    return {
        "schema_version": "2.0", "tor": load(tor), "rab": load(rab), "format_check": load(format_check),
        "extraction_path": "team1", "warnings": [WARNING],
    }
