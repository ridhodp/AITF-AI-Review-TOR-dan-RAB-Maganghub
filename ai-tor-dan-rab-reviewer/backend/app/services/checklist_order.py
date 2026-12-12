"""Urutan item checklist menurut kodenya, mis. I.A.1 < I.B.1 < I.M.2 < I.M.10 < II.A.1 < III.A.1 < IV.A.1.

Bagian pertama dibaca sebagai angka Romawi, bagian angka dibandingkan sebagai bilangan, dan
huruf menurut abjad. Huruf besar/kecil dan spasi di tepi diabaikan. Item tanpa kode diletakkan
paling akhir. Frontend memakai aturan yang sama (``frontend/src/checklistOrder.ts``).
"""
from __future__ import annotations

import re
from typing import Any

_ROMAN = re.compile(r"^(X{0,3})(IX|IV|V?I{0,3})$")
_VALUES = {"I": 1, "V": 5, "X": 10}


def _roman(text: str) -> int | None:
    if not text or not _ROMAN.match(text):
        return None
    total = 0
    for index, char in enumerate(text):
        value = _VALUES[char]
        following = _VALUES[text[index + 1]] if index + 1 < len(text) else 0
        total += -value if value < following else value
    return total


def code_key(code: Any) -> tuple:
    """Kunci pengurutan untuk satu kode tampilan."""
    text = str(code or "").strip().upper()
    if not text:
        return (1, ())
    key = []
    for index, part in enumerate(text.split(".")):
        number = int(part) if part.isdigit() else (_roman(part) if index == 0 else None)
        key.append((0, number, "") if number is not None else (1, 0, part))
    return (0, tuple(key))


def sort_by_code(items: list[dict[str, Any]]) -> None:
    """Urutkan item (di tempat) menurut ``display_code``; urutan item berkode sama tidak berubah."""
    items.sort(key=lambda item: code_key(item.get("display_code")))
