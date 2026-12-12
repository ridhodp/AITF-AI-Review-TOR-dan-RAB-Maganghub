"""Pencarian teks sederhana untuk daftar: sebagian kata, tanpa membedakan huruf besar/kecil."""
from __future__ import annotations

from typing import Any, Iterable

from sqlalchemy import or_
from sqlalchemy.sql.elements import ColumnElement

ESCAPE = "\\"


def like_pattern(text: str) -> str:
    """Pola ``ILIKE`` "mengandung"; ``%``, ``_``, dan ``\\`` dari pengguna dibaca apa adanya, bukan sebagai pola."""
    cleaned = " ".join(text.split())
    escaped = cleaned.replace(ESCAPE, ESCAPE * 2).replace("%", ESCAPE + "%").replace("_", ESCAPE + "_")
    return f"%{escaped}%"


def contains_text(text: str, columns: Iterable[Any]) -> ColumnElement[bool]:
    """Baris yang salah satu kolomnya mengandung ``text``."""
    pattern = like_pattern(text)
    return or_(*(column.ilike(pattern, escape=ESCAPE) for column in columns))
