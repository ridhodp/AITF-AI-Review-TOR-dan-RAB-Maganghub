"""Koreksi salah baca OCR pada uraian BAS hasil ``ekstrak_segmen_beban.py --fix-ocr``.

KEP-331 adalah PDF hasil pindaian; IV.B mencocokkan uraian akun RAB dengan uraian BAS kata per kata, jadi uraian yang
salah baca membuat akun yang benar dinilai tidak sesuai. Koreksi Tim A (``OCR_FIXES``) belum menangkap semua; yang di
sini hanya kata utuh yang sudah terlihat di KEP-331, ditambah pola ``eij`` → ``erj`` (Keija, Kineija, Prakeija,
Peijanjian, teijadi). Pola umum ``ij`` → ``rj`` sengaja tidak dipakai karena merusak kata yang benar (Kebijakan,
Elpiji, Dijual, Kontijensi, Perijinan). Hanya untuk JSON BAS, bukan teks RAB/TOR (mis. "Eijkman" akan rusak).
"""
from __future__ import annotations

import re
from typing import Any

_WORDS = {
    "belania": "belanja", "belsmja": "belanja", "belginja": "belanja",
    "pemeliharasin": "pemeliharaan", "tunjanggin": "tunjangan",
}
_WORD = re.compile(r"\b(" + "|".join(_WORDS) + r")\b", re.IGNORECASE)
_EIJ = re.compile(r"eij", re.IGNORECASE)


def _same_case(source: str, target: str) -> str:
    """Huruf besar-kecil mengikuti kata asal: BELANIA → BELANJA, Belania → Belanja."""
    if source.isupper():
        return target.upper()
    if source[:1].isupper():
        return target[:1].upper() + target[1:]
    return target


def fix_text(text: str) -> str:
    text = _WORD.sub(lambda match: _same_case(match.group(0), _WORDS[match.group(0).lower()]), text)
    return _EIJ.sub(lambda match: "".join("r" if char == "i" else "R" if char == "I" else char for char in match.group(0)), text)


def fix_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Koreksi ``uraian_akun`` dan ``penjelasan`` di tempat; kembalikan koreksi uraian untuk ditampilkan ke ROCAN."""
    fixes = []
    for row in rows:
        for key in ("uraian_akun", "penjelasan"):
            before = row.get(key)
            if not isinstance(before, str):
                continue
            after = fix_text(before)
            if after != before:
                row[key] = after
                if key == "uraian_akun":
                    fixes.append({"kode_akun": row.get("kode_akun"), "sebelum": before, "sesudah": after,
                                  "halaman": row.get("physical_page")})
    return fixes
