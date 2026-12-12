"""Rantai judul ("A > B > C") dan teks berhuruf kapital semua dalam bentuk yang enak dibaca pengguna.

Dipakai untuk judul tarif SBM di hasil IV.C (dari Tim A) dan bagian dokumen acuan di bukti Tim B.
"""
from __future__ import annotations

import re

SEPARATOR = " > "
KEEP_LEVELS = 2  # rantai judul hanya ditulis dua tingkat terakhirnya

# Singkatan berhuruf vokal yang tetap ditulis kapital. Singkatan tanpa huruf vokal (SBM, PNS, BMN, RPJMN) dikenali sendiri.
_ACRONYMS = {
    "ASN", "ATK", "APBN", "APBD", "BAS", "BAKTI", "BPK", "BPKP", "DIPA", "IDR", "IKK", "IKU", "KAK", "KEP", "KPA", "KRO", "LHP",
    "OPD", "PMK", "PPPK", "RAB", "RO", "SAI", "SPIP", "TA", "TOR", "UAPPA", "UKPBJ", "UPT", "USD", "PUI", "KMK", "UU",
    "DKI", "OH", "OJK", "BI", "ITE", "AI", "IT", "UMKM", "BUMN", "PUPR", "TIK", "SIM", "KL", "PNBP", "ESDM",
}
_ROMAN = re.compile(r"(?=[IVX])X{0,3}(?:IX|IV|V?I{0,3})")  # I-XXXIX: nomor bab dan eselon
# Kata sambung yang ditulis huruf kecil bila bukan kata pertama.
# "dalam" tidak termasuk: bagian dari istilah ("Perjalanan Dinas Dalam Negeri").
_SMALL = {"dan", "atau", "di", "ke", "dari", "untuk", "yang", "per", "pada", "dengan", "sebagai", "oleh", "serta", "tentang"}
_WORD = re.compile(r"[A-Za-z]+")
_VOWEL = re.compile(r"[AEIOU]")


def _word(match: re.Match[str], first: bool) -> str:
    word = match.group(0)
    if len(word) < 2 or not word.isupper() or word in _ACRONYMS or not _VOWEL.search(word) or _ROMAN.fullmatch(word):
        return word
    lower = word.lower()
    return lower if lower in _SMALL and not first else lower.capitalize()


def readable_caps(text: str) -> str:
    """Kata berhuruf kapital semua ditulis huruf judul ("BIAYA PERJALANAN DINAS" -> "Biaya Perjalanan Dinas").

    Singkatan (SBM, PNS, KPA, ...), angka romawi (II, IV), dan kata yang tidak kapital semua tidak diubah.
    """
    return _WORD.sub(lambda match: _word(match, match.start() == 0), text)


def last_level(path: str) -> str:
    """Tingkat terakhir yang tidak kosong dari rantai judul (``"BAB II > Bagian Kedua > Pasal 5"`` -> ``"Pasal 5"``)."""
    levels = [part.strip() for part in path.split(SEPARATOR) if part.strip()]
    return levels[-1] if levels else ""


def short_path(path: str, keep: int | None = KEEP_LEVELS) -> str:
    """``keep`` tingkat terakhir rantai judul (``None``: semua), tanpa tingkat yang sama berurutan, dengan ``readable_caps``.

    ``"SATUAN BIAYA PERJALANAN DINAS > SATUAN BIAYA UANG HARIAN > Uang Harian > LUAR KOTA"`` -> ``"Uang Harian > Luar Kota"``.
    """
    levels: list[str] = []
    for level in (part.strip() for part in path.split(SEPARATOR)):
        if level and (not levels or level.casefold() != levels[-1].casefold()):
            levels.append(level)
    return SEPARATOR.join(readable_caps(level) for level in (levels[-keep:] if keep else levels))
