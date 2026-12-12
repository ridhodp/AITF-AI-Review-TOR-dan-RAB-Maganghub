"""Bagian TOR berjudul tertentu, dicari langsung di teks per halaman (``tor_halaman``).

Ekstraktor menormalkan judul TOR ke bagian baku, sehingga subjudul seperti "c. Lokasi" atau "C. Coverage" bisa
dilebur ke bagian lain atau hilang, dan subjudul Metode Pelaksanaan bisa dipisah sehingga isinya terbaca kosong.
Modul ini membaca judul langsung dari teks halaman sebagai tambahan bagian ekstraktor.
"""
from __future__ import annotations

import re

from app.services.review.documents import TorDocument, TorSection
from app.services.review.sections import TOR_SECTIONS

MAX_LINES = 400  # batas isi bagian bila judul berikutnya tidak ditemukan

# Penanda judul: "7.", "a.", "1)", "D.", "IV." di awal baris.
_MARKER = re.compile(r"^\s*(?P<marker>(?:\d{1,2}|[A-Za-z]|[IVXLC]{1,5})[.)])\s+(?P<title>\S.*?)\s*:?\s*$")
_BULLET = re.compile(r"^\s*[•●\-–*▪◦]")
_TOC = re.compile(r"\.{4,}|…{2,}")
_CHAPTER = ("huruf_besar", "romawi")


def _plain(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^0-9a-z]+", " ", (text or "").lower())).strip()


# Judul bagian TOR baku ("Penerima Manfaat", "Kurun Waktu", ...): judul bernomor yang persis salah satunya menutup bagian
# yang sedang dibaca, apa pun penandanya. Mis. "a. Lokasi" berhenti di "b. Penerima Manfaat".
_STANDARD_TITLES = frozenset(alias for _, aliases in TOR_SECTIONS.values() for alias in aliases)


def _style(marker: str) -> tuple[str, str]:
    """Jenis penanda: ``("angka" | "huruf_kecil" | "huruf_besar" | "romawi", "." | ")")``."""
    body, punct = marker[:-1], marker[-1]
    if body.isdigit():
        kind = "angka"
    elif re.fullmatch(r"[IVXLC]+", body) and len(body) > 1:
        kind = "romawi"
    elif body.isupper():
        kind = "huruf_besar"
    else:
        kind = "huruf_kecil"
    return kind, punct


def _ends_section(found: tuple[str, str], heading: tuple[str, str] | None) -> bool:
    """Penanda yang menutup bagian: sejenis dengan penanda judulnya (mis. "8." sesudah "7."), atau judul bab (huruf
    besar/romawi) bila judulnya sendiri bukan bab. Tanpa penanda di judulnya, hanya judul bab."""
    if heading is not None and found == heading:
        return True
    return found[0] in _CHAPTER and (heading is None or heading[0] not in _CHAPTER)


def find_section(tor: TorDocument, title: str) -> TorSection | None:
    """Bagian berjudul persis ``title`` (bukan baris daftar isi atau butir daftar) beserta isinya sampai judul setingkat
    berikutnya atau judul bagian TOR baku lain, sebagai ``TorSection`` berjudul ``title``; ``None`` bila tidak ada."""
    wanted = _plain(title)
    lines = [(page.number, line) for page in tor.pages for line in page.raw.splitlines() if line.strip()]
    for position, (page, text) in enumerate(lines):
        if _TOC.search(text) or _BULLET.match(text):
            continue
        match = _MARKER.match(text)
        if _plain(match.group("title") if match else text) != wanted:
            continue
        heading = _style(match.group("marker")) if match else None
        body: list[str] = []
        for _, following in lines[position + 1:position + 1 + MAX_LINES]:
            found = _MARKER.match(following)
            if found and not _TOC.search(following):
                next_title = _plain(found.group("title"))
                if _ends_section(_style(found.group("marker")), heading) or (
                        next_title in _STANDARD_TITLES and next_title != wanted):
                    break
            body.append(following.rstrip())
        return TorSection(index=-1, title=title, text="\n".join(body), pages=(page,))
    return None
