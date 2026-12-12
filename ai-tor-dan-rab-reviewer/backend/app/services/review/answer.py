"""Pembacaan jawaban LLM yang dipakai bersama oleh Tim A dan Tim B."""
from __future__ import annotations

import json
import re
import unicodedata
from typing import Any

# Penanda ``needs_check``: model menilai lolos/logis, tetapi buktinya tidak ditemukan di TOR. Hasil AI tetap dipakai
# dan ROCAN diminta memeriksanya (Tim A dan Tim B memakai kalimat yang sama agar dikelompokkan bersama di Verifikasi).
NEEDS_CHECK = "Bukti kutipan tidak ditemukan di TOR"


def normalize(text: str) -> str:
    """Huruf kecil, spasi dan tanda hubung diseragamkan, supaya kutipan dibandingkan secara adil."""
    text = unicodedata.normalize("NFKC", text).replace("\ufffd", "-")
    text = re.sub(r"[\u2010-\u2015\u2212]", "-", text)
    return re.sub(r"\s+", " ", text).strip().casefold()


def parse_answer(raw: str) -> dict[str, Any]:
    """Objek JSON pertama pada jawaban; pagar kode dan teks pembuka diabaikan."""
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip())
    start = text.find("{")
    if start < 0:
        raise ValueError("tidak ada objek JSON")
    value, _ = json.JSONDecoder().raw_decode(text[start:])
    if not isinstance(value, dict):
        raise ValueError("jawaban bukan objek")
    return value
