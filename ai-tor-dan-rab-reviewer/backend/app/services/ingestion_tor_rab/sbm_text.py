"""Teks hasil IV.C (harga satuan terhadap SBM) dari ``checklist_rab`` Tim A dalam bentuk yang dipahami pengguna.

Tim A menulis kode alasan teknis (``PADANAN_TIDAK_ADA 21``), istilah internal (LOLOS, MANUAL), rantai judul SBM lengkap
berhuruf kapital, dan catatan pencocokan di kolom Keterangan. Modul ini hanya mengubah bentuk kalimat baku Tim A yang
dikenali; teks yang bentuknya lain dibiarkan apa adanya.
"""
from __future__ import annotations

import re
from collections import Counter
from typing import Any, Sequence

from app.services.review.evidence_codes import join
from app.services.review.headings import SEPARATOR, readable_caps, short_path

# Kode alasan item IV.C Tim A -> frasa sesudah jumlah item ("21 item tidak memiliki padanan SBM").
REASONS = {
    "PADANAN_TIDAK_ADA": "tidak memiliki padanan SBM",
    "PROVINSI_TIDAK_DISEBUT": "tidak menyebut nama provinsi",
    "PROVINSI_AMBIGU": "menyebut lebih dari satu provinsi",
    "KANDIDAT_BANYAK": "cocok dengan beberapa tarif SBM yang besarannya berbeda",
    "KONTEKS_BANYAK": "cocok dengan lebih dari satu kelompok tarif SBM",
    "KURS_BELUM_ADA": "belum dapat dikonversi ke USD karena kurs belum tersedia",
    "MATA_UANG_ASING": "perjalanan luar negeri yang perlu konversi kurs",
    "LUAR_NEGERI_KONVERSI": "perjalanan luar negeri yang perlu konversi kurs",
    "LOKASI_DALAM_NEGERI": "berlokasi di dalam negeri pada akun perjalanan luar negeri",
    "NEGARA_TIDAK_TERDETEKSI": "tidak menyebut negara tujuan",
    "UANG_HARIAN_FULLDAY": "uang harian fullday yang tidak diatur SBM",
    "UANG_JENIS_TIDAK_JELAS": "uang harian atau representasi tanpa keterangan luar kota, dalam kota, atau diklat",
    "JENIS_UANG_HARIAN_TIDAK_JELAS": "uang harian yang jenisnya belum jelas",
    "JENIS_UANG_HARIAN_KONFLIK": "uang harian berwilayah pada akun paket meeting",
    "WILAYAH_TIDAK_TERDETEKSI": "tidak menyebut wilayah",
    "WILAYAH_AMBIGU": "menyebut nama wilayah yang cocok dengan lebih dari satu daerah",
    "WILAYAH_BANYAK": "menyebut lebih dari satu wilayah",
    "WILAYAH_TIDAK_DIATUR": "berwilayah yang tidak tercantum di tarif SBM",
    "WILAYAH_TIPE_BEDA": "berjenis wilayah (provinsi/kota/kabupaten) yang berbeda dengan tarif SBM",
    "ESELON_TIDAK_TERDETEKSI": "tidak menyebut eselon atau golongan",
    "TIER_TIDAK_COCOK": "bereselon atau golongan yang tidak cocok dengan tarif SBM",
    "KATEGORI_TIDAK_TERDETEKSI": "tidak menyebut jenisnya (mis. makan atau kudapan)",
    "TAG_TIDAK_COCOK": "tidak cocok dengan pembeda tarif SBM",
    "RUTE_TIDAK_COCOK": "berute yang tidak sesuai dengan tarif SBM",
    "TARIF_TIDAK_DIBACA": "bertarif SBM yang tidak dapat dibaca otomatis",
    "DAPAT_DILAMPAUI": "bertarif SBM yang boleh dilampaui (Lampiran II)",
    "HARGA_KOSONG": "tidak memiliki harga satuan",
    "HARGA_BUKAN_SATUAN": "berharga jauh di atas batas, kemungkinan berisi nilai total",
    "NARASUMBER_DISETARAKAN": "honor narasumber non-pejabat yang mengikuti penyetaraan KPA",
    "AKUN_TIDAK_SESUAI": "bertarif SBM yang tidak termasuk rincian akun RAB-nya",
    "HARGA_MELEBIHI_BATAS": "melebihi batas tertinggi",
    "HARGA_DI_ATAS_SEMUA_TARIF": "melebihi semua kemungkinan tarif SBM",
}
_MANUAL_RESULTS = {"MANUAL", "DILEWATI"}
MANUAL_ADVICE = ('Periksa item dengan hasil "Periksa manual" pada Rincian, lalu lengkapi uraiannya (mis. nama provinsi, eselon, '
                 "atau jenis tarif) agar dapat dicocokkan dengan Standar Biaya Masukan.")
MAX_SBM_NUMBERS = 5
# Panjang padanan yang ditulis ``checklist_rab`` (``padanan_txt[:200]``); padanan sepanjang ini terpotong.
PADANAN_LIMIT = 200
# Salah ketik di kalimat baku Tim A.
_TYPOS = {"perjalana dinas": "perjalanan dinas"}

_EXCEEDED = re.compile(r"(?s)^(?P<head>\d+ item melebihi batas tertinggi .*?\. )Contoh baris (?P<no>\d+): (?P<example>.*?) "
                       r"Rincian kode: (?P<codes>[^.]*)\.(?P<tail>.*)$")
_UNDECIDED = re.compile(r"(?s)^(?P<ok>\d+) dari (?P<total>\d+) item yang diperiksa LOLOS; (?P<manual>\d+) item MANUAL\. "
                        r"Rincian kode: (?P<codes>[^.]*)\.(?P<tail>.*)$")
_CODE_COUNT = re.compile(r"([A-Z][A-Z_]+) (\d+)")
# Catatan pencocokan internal di Keterangan (``keterangan_item`` Tim A), selalu berurutan sesudah alasan utamanya.
_TECHNICAL = re.compile(r" ?(?:Cara pencocokan|Wilayah uraian|Kata tidak dikenali): [^.]*\.")
# Kandidat Tim A diambil sebelum disaring wilayah/jabatan (mis. tarif Aceh untuk RAB Jawa Barat); besaran yang benar sudah
# ada di kolom Besaran SBM, jadi kalimat kandidat dibuang.
_CANDIDATES = re.compile(r" ?Kandidat SBM: .*$", re.S)
_ROUTE = re.compile(r"Rute: asal [^(]*\(")
_REGION = re.compile(r"\(wilayah ([^)]*)\)")


def reason_phrase(code: str) -> str:
    """Frasa kode alasan; kode baru yang belum dikenal ditulis sebagai kata biasa."""
    return REASONS.get(code, code.lower().replace("_", " "))


def counted(counts: Sequence[tuple[str, int]]) -> str:
    """``[("PADANAN_TIDAK_ADA", 21), ...]`` -> ``"21 tidak memiliki padanan SBM, …, dan 2 …"``, kode sama digabung."""
    merged: Counter[str] = Counter()
    for code, count in counts:
        merged[reason_phrase(code)] += count
    return join([f"{count} {phrase}" for phrase, count in merged.most_common()])


def _cut(text: str) -> tuple[str, str, bool]:
    """(padanan, kunci tarif, terpotong?) dari padanan Tim A.

    ``checklist_rab`` memotong padanan di ``PADANAN_LIMIT`` karakter, lalu kadang menyambung kunci tarif yang sama untuk
    semua kandidat (``"... > Paket Kegiata > FULLBOARD"``). Padanan yang tepat sepanjang batas itu dianggap terpotong.
    """
    if len(text) == PADANAN_LIMIT:
        return text, "", True
    key = text[PADANAN_LIMIT + len(SEPARATOR):]
    if text[PADANAN_LIMIT:].startswith(SEPARATOR) and key and SEPARATOR not in key and " / " not in key:
        return text[:PADANAN_LIMIT], key, True
    return text, "", False


def short_padanan(text: str) -> str:
    """Judul tarif SBM di kolom Padanan: tiap padanan (dipisah " / ") hanya dua tingkat terakhirnya.

    Padanan yang terpotong Tim A tidak ditampilkan setengah kata: kandidat terakhir yang terpotong diganti "dan tarif
    lain", atau, bila hanya ada satu kandidat, kata yang terpotong diberi "…".
    """
    if not text.strip() or text.strip() == "-":
        return text
    body, key, cut = _cut(text)
    parts = [part for part in body.split(" / ") if part.strip()]
    more = cut and len(parts) > 1
    if more:
        parts = parts[:-1]
    elif cut:
        parts[-1] = parts[-1].rstrip(" >") + "…"
    shown = list(dict.fromkeys(short_path(part) for part in parts)) + (["dan tarif lain"] if more else [])
    # kunci tarif berlaku untuk semua kandidat: ditulis dalam kurung, bukan sebagai tingkat judul kandidat terakhir
    return " / ".join(shown) + (f" ({readable_caps(key)})" if key else "")


def _number_key(number: str) -> tuple[Any, ...]:
    return tuple((0, int(part)) if part.isdigit() else (1, part) for part in number.split("."))


def sbm_numbers(text: str) -> str:
    """Nomor tarif SBM unik dan urut menurut angkanya; lebih dari ``MAX_SBM_NUMBERS`` diringkas "dan N lainnya"."""
    numbers = list(dict.fromkeys(part.strip() for part in text.split(",") if part.strip()))
    if len(numbers) <= 1:
        return text
    numbers.sort(key=_number_key)
    if len(numbers) <= MAX_SBM_NUMBERS:
        return ", ".join(numbers)
    return ", ".join(numbers[:MAX_SBM_NUMBERS]) + f", dan {len(numbers) - MAX_SBM_NUMBERS} lainnya"


def readable_sentence(text: str, padanan: str = "") -> str:
    """Kalimat alasan Tim A untuk satu item: judul padanan dipendekkan, rute dan wilayah tidak berhuruf kapital semua."""
    if padanan.strip() and padanan.strip() != "-" and padanan in text:
        text = text.replace(padanan, short_padanan(padanan))
    text = _ROUTE.sub(lambda match: readable_caps(match.group(0)), text)
    text = _REGION.sub(lambda match: f"(wilayah {match.group(1).title() if match.group(1).islower() else match.group(1)})", text)
    for wrong, right in _TYPOS.items():
        text = text.replace(wrong, right)
    return text


def clean_note(note: str, padanan: str = "") -> str:
    """Kolom Keterangan: tanpa catatan pencocokan internal dan tanpa daftar kandidat Tim A."""
    return readable_sentence(_TECHNICAL.sub("", _CANDIDATES.sub("", note)), padanan).strip()


def _column(headers: Sequence[Any], name: str) -> int | None:
    return next((index for index, header in enumerate(headers) if str(header) == name), None)


def _cell(row: Any, index: int | None) -> str:
    if index is None or not isinstance(row, (list, tuple)) or index >= len(row) or row[index] is None:
        return ""
    return str(row[index])


def clean_rows(headers: Any, rows: Any) -> Any:
    """Baris rincian IV.C dengan kolom Padanan, No SBM, dan Keterangan yang dirapikan; bentuk lain dikembalikan apa adanya."""
    if not isinstance(headers, list) or not isinstance(rows, list):
        return rows
    padanan, numbers = _column(headers, "Padanan SBM"), _column(headers, "No SBM")
    note = _column(headers, "Keterangan (reasoning)")
    cleaned = []
    for row in rows:
        if not isinstance(row, (list, tuple)):
            cleaned.append(row)
            continue
        row = list(row)
        original = _cell(row, padanan)
        if note is not None and note < len(row) and isinstance(row[note], str):
            row[note] = clean_note(row[note], original)
        if numbers is not None and numbers < len(row) and isinstance(row[numbers], str):
            row[numbers] = sbm_numbers(row[numbers])
        if padanan is not None and padanan < len(row) and isinstance(row[padanan], str):
            row[padanan] = short_padanan(row[padanan])
        cleaned.append(row)
    return cleaned


def manual_counts(headers: Any, rows: Any) -> list[tuple[str, int]]:
    """Jumlah item berhasil "Periksa manual" per kode alasan, terbanyak dulu."""
    if not isinstance(headers, list) or not isinstance(rows, list):
        return []
    code, result = _column(headers, "Kode alasan"), _column(headers, "Hasil")
    if code is None or result is None:
        return []
    counts = Counter(_cell(row, code) for row in rows if _cell(row, result).upper() in _MANUAL_RESULTS)
    return [(name or "-", count) for name, count in counts.most_common()]


def reason(alasan: str, headers: Any = None, rows: Any = None) -> str:
    """Alasan butir IV.C dengan kode teknis diganti kalimat.

    - "N item melebihi batas … Contoh baris 64: … Rincian kode: …" -> contoh menyebut "baris 64 di Rincian", lalu
      "Selain itu, M item perlu diperiksa manual: …" (dari baris rincian; item yang melebihi batas tidak diulang);
    - "A dari B item yang diperiksa LOLOS; C item MANUAL. Rincian kode: …" -> "A dari B item tidak melebihi batas
      tertinggi; C item perlu diperiksa manual: …".
    Tanpa baris rincian, daftar kode dari kalimat Tim A dipakai.
    """
    manual = manual_counts(headers, rows)
    if exceeded := _EXCEEDED.match(alasan):
        example_row = next((row for row in rows or [] if _cell(row, _column(headers or [], "No")) == exceeded.group("no")), None)
        example = readable_sentence(exceeded.group("example"), _cell(example_row, _column(headers or [], "Padanan SBM")))
        text = f"{exceeded.group('head')}Contoh (baris {exceeded.group('no')} di Rincian): {example}"
        if manual:
            text += f" Selain itu, {sum(count for _, count in manual)} item perlu diperiksa manual: {counted(manual)}."
        return text + exceeded.group("tail")
    if undecided := _UNDECIDED.match(alasan):
        codes = manual or [(code, int(count)) for code, count in _CODE_COUNT.findall(undecided.group("codes"))]
        listing = f": {counted(codes)}" if codes else ""
        return (f"{undecided.group('ok')} dari {undecided.group('total')} item tidak melebihi batas tertinggi; "
                f"{undecided.group('manual')} item perlu diperiksa manual{listing}.{undecided.group('tail')}")
    return readable_sentence(alasan)
