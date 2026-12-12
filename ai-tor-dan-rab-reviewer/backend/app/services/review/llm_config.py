"""Prompt EXP05 Tim B dari ``llm_config.json``: satu-satunya sumber teks yang dipakai saat adapter allscreen dilatih.

File JSON disalin apa adanya dari Tim B ("jangan diubah tanpa retrain"); modul ini hanya membacanya:

- ``SYSTEM_S1`` / ``SYSTEM_S2``: system prompt penilaian butir (Screening 1) dan kategori (Screening 2).
- ``S1_TEXTS``: ``(kode butir, kode aspek) -> (pertanyaan, syarat lolos)`` dari ``s1_checklist``. Kode aspek mengikuti
  ``CHECKLISTS_SCREENING1`` (``II.B.1-WHAT`` -> ``("II.B.1", "WHAT")``; butir satu aspek memakai kode query-nya).
- ``S2_CATEGORIES``: isi kategori dari ``s2_kategori`` (nama, ciri, contoh), untuk isian awal tabel kategori.
- ``NOT_A_TRAIT``: baris ``BUKAN CIRI``.
- ``GENERATION``: pengaturan inference (``max_tokens``, ``timeout``).
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

CONFIG: dict[str, Any] = json.loads(Path(__file__).with_name("llm_config.json").read_text(encoding="utf-8"))

SYSTEM_S1: str = CONFIG["system"]["S1"]
SYSTEM_S2: str = CONFIG["system"]["S2"]
GENERATION: dict[str, Any] = CONFIG["generation"]

# Butir satu aspek: kode query di ``CHECKLISTS_SCREENING1`` (aspek butir banyak aspek ada di kodenya, mis. II.B.1-WHAT).
_SINGLE_QUERY = {"II.A.1": "klasifikasi", "II.B.2": "RISIKO"}


def s1_texts(config: dict[str, Any]) -> dict[tuple[str, str], tuple[str, str]]:
    """``(kode butir, kode aspek) -> (pertanyaan, syarat lolos)`` dari ``s1_checklist`` sebuah file prompt."""
    texts = {}
    for entry in config["s1_checklist"]:
        code, _, aspect = entry["kode"].partition("-")
        texts[(code, aspect or _SINGLE_QUERY[code])] = (entry["pertanyaan"], entry["syarat_lolos"])
    return texts


S1_TEXTS: dict[tuple[str, str], tuple[str, str]] = s1_texts(CONFIG)

# "K1 RO Wajib: <ciri>. Contoh: <contoh>" dan "SISA: K4 RO Non-Strategis: <ciri>. Contoh: <contoh>".
_CATEGORY_LINE = re.compile(r"^(?:SISA: )?(?P<code>K\d+) (?P<name>[^:]+): (?P<trait>.*?)\. Contoh: (?P<example>.*)$")


def _s2_categories() -> dict[str, dict[str, str]]:
    categories = {}
    for line in CONFIG["s2_kategori"]:
        match = _CATEGORY_LINE.match(line)
        if match:
            categories[match["code"]] = {"name": match["name"], "trait": match["trait"], "example": match["example"],
                                         "fallback": line.startswith("SISA: ")}
    return categories


S2_CATEGORIES: dict[str, dict[str, str]] = _s2_categories()
NOT_A_TRAIT: str = next(line.removeprefix("BUKAN CIRI: ") for line in CONFIG["s2_kategori"] if line.startswith("BUKAN CIRI: "))
