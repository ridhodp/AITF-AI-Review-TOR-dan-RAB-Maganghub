"""Penghubung ke kode ekstraksi dan pemeriksaan berbasis aturan milik Tim A.

Kode Tim A ada di ``backend/third_party/tima`` (lihat ``PROVENANCE.md`` di sana) dan **tidak diubah**. Modul ini
hanya memanggilnya dan menerjemahkan hasilnya ke kontrak ``extract()`` (``docs/api/team-a-extraction.md``, v2.0):

- ``tor``           : bagian TOR berjudul. Bagian kanonik Tim A (``llm_sections``, bentuk yang sama dengan data latih
                      model I.M-I.R) ditambah bagian mentah yang belum terwakili, agar butir Tim B dan pilihan
                      "Bagian TOR" di checklist mendapat seluruh isi TOR.
- ``rab``           : keluaran ``ExtractorRAB.parse_rab``.
- ``format_check``  : baris ``checklist_tor`` (kecuali I.M-I.R, yang dinilai LLM aplikasi) dan ``checklist_rab``
                      (Bagian III dan IV.B-D), dengan status ``LOLOS/TIDAK/MANUAL`` diterjemahkan ke status kita.
                      ``MANUAL`` berarti Tim A tidak bisa memutuskan, jadi menjadi ``Terjadi Kesalahan pada proses``.
                      Butir IV.B-D membawa tabel rincian Tim A (``rincian``) untuk pop-up "Rincian" di aplikasi.
- ``tim_a``         : bahan penilaian I.M-I.R persis seperti pipeline Tim A (``tor_rab_checklist.build_units``): pesan
                      user per unit model (sama dengan data latih) dan status label tiap butir untuk aturan gabungannya.

Tabel SBM/BAS yang dipakai IV.B/IV.C bisa diganti ROCAN (``app.services.reference_tables``); ``use_reference_tables``
mengisi ulang variabel global ``checklist_rab`` yang dibangun dari tabel itu saat diimpor.

Modul Tim A memakai konfigurasi dan cache global, jadi seluruh pemanggilannya diserialkan dengan satu kunci.
Modul itu juga memuat data referensi besar saat pertama dipakai (sekitar 5 detik), karena itu diimpor malas.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import sys
import tempfile
import threading
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx

from app.core.config import settings
from app.schemas.result import ERROR_STATUS
from app.services.ingestion_tor_rab import sbm_text
from app.services.ingestion_tor_rab.errors import ExtractionFailed
from app.services.ingestion_tor_rab.rab_refine import refine_client, refine_rab
from app.services.ingestion_tor_rab.vlm import RemoteFigureVLM
from app.services.reference_tables import sbm_numbers
from app.services.reference_tables.builtin import TableFile, builtin_for
from app.services.review.sections import matching_sections
from app.services.review.tim_a_criteria import TIM_A_CRITERIA

logger = logging.getLogger(__name__)

SCHEMA_VERSION = "2.0"
THIRD_PARTY = Path(__file__).resolve().parents[3] / "third_party" / "tima"

_LOCK = threading.Lock()
_loaded: SimpleNamespace | None = None

_STATUS = {"LOLOS": "Sesuai", "TIDAK": "Tidak Sesuai atau perlu revisi"}  # selain itu (MANUAL): Terjadi Kesalahan pada proses
_ERROR_TEXT_LIMIT = 200

# Tabel rincian Tim A (``detail_headers``/``detail_rows``, IV.D juga ``summary_*``) untuk pop-up "Rincian".
_DETAIL_TITLES = {"IV.B": "Rincian Reviu Kodefikasi Komponen Belanja", "IV.C": "Rincian Reviu Harga Satuan terhadap SBM",
                  "IV.D": "Rincian Reviu Komponen Biaya Pendukung"}
_IV_D_TABLES = ("Rincian Komponen Pendukung", "Rincian Perhitungan Komponen Pendukung")
_BAS_REFERENCE = "Kepdirjen Perbendaharaan Nomor KEP-331/PB/2021"
# Lokasi = jalur JSON internal; Kode alasan = kode teknis (alasannya sudah ada di Keterangan).
_DETAIL_DROPPED = {"Lokasi", "Kode alasan"}
_DETAIL_RENAMED = {"Keterangan (reasoning)": "Keterangan", "Besaran SBM (dibandingkan)": "Besaran SBM"}
_DETAIL_RESULT = {"LOLOS": "Sesuai", "TIDAK": "Tidak sesuai", "MANUAL": "Periksa manual", "DILEWATI": "Dilewati"}
MAX_DETAIL_ROWS = 2_000
# Tim A menulis angka dengan format Inggris ("8,190,000", "1.54%"); di tabel rincian ditulis format Indonesia.
_EN_THOUSANDS = re.compile(r"(?<![\d.,])\d{1,3}(?:,\d{3})+(?:\.\d+)?(?![\d,])")
_EN_PERCENT = re.compile(r"(?<![\d.,])(\d+)\.(\d+)%")
_SWAP_SEPARATORS = str.maketrans(",.", ".,")


def indonesian_numbers(text: str) -> str:
    """``8,190,000`` -> ``8.190.000`` dan ``1.54%`` -> ``1,54%``. Angka tanpa pemisah (kode akun, nomor) tidak diubah."""
    text = _EN_THOUSANDS.sub(lambda match: match.group(0).translate(_SWAP_SEPARATORS), text)
    return _EN_PERCENT.sub(r"\1,\2%", text)


def _load() -> SimpleNamespace:
    """Muat modul Tim A sekali. Lingkungan diatur dulu karena modul membaca ``os.environ`` saat diimpor."""
    global _loaded
    if _loaded is not None:
        return _loaded
    cache = Path(os.environ.get("TIMA_CACHE_DIR") or tempfile.gettempdir()) / "tima-cache"
    cache.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("CHECKLIST_CACHE_DIR", str(cache))
    os.environ.setdefault("CHECKLIST_KATALOG_DIR", str(cache))
    # Hanya pemeriksaan berbasis aturan: butir I.M-I.R dinilai LLM aplikasi, jadi modul Tim A tidak boleh memanggil endpoint SFT.
    os.environ["SFT_ENDPOINT_URL"] = ""
    for sub in ("ekstraktor", "checklist"):
        path = str(THIRD_PARTY / sub)
        if path not in sys.path:
            sys.path.insert(0, path)
    import checklist_common
    import checklist_rab
    import checklist_tor
    import ExtractorRAB
    import rab_llm_refine
    import tor_extractor
    import tor_rab_checklist

    _loaded = SimpleNamespace(tor=tor_extractor, rab=ExtractorRAB, ctor=checklist_tor, crab=checklist_rab, common=checklist_common,
                              trc=tor_rab_checklist, refine=rab_llm_refine)
    return _loaded


def _short(exc: Exception) -> str:
    """Jenis galat saja, ditambah pesan yang tidak memuat path berkas (path storage tidak boleh tampil ke pengguna)."""
    text = str(exc)[:_ERROR_TEXT_LIMIT]
    return type(exc).__name__ if ("/" in text or "\\" in text) else f"{type(exc).__name__}: {text}".strip(": ")


# ---------------------------------------------------------------------------
# TOR
# ---------------------------------------------------------------------------

def tor_sections(canonical: list[dict[str, Any]], records: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Bagian kanonik Tim A lebih dulu, lalu bagian mentah yang belum terwakili.

    Bagian mentah dianggap terwakili bila judulnya cocok dengan kunci bagian TOR yang sudah dicakup bagian kanonik.
    Bagian mentah yang judulnya tidak dikenali (mis. identitas di kepala dokumen) tetap ikut.
    """
    result = [{"section_title": str(entry["section_title"]), "context": str(entry["context"])} for entry in canonical]
    covered: set[str] = set()
    for entry in result:
        covered |= matching_sections(entry["section_title"])
    for record in records:
        title, context = str(record.get("section_title") or "").strip(), str(record.get("context") or "")
        if not context.strip():
            continue
        keys = matching_sections(title)
        if keys and keys <= covered:
            continue
        result.append({"section_title": title or "(tanpa judul)", "context": context})
    return result


# ---------------------------------------------------------------------------
# format_check
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Names:
    """Nama yang dapat dibaca untuk istilah internal Tim A.

    - ``fields``: kode isian TOR (mis. ``I.A``) -> labelnya (``Kementerian Negara/Lembaga``), dari ``checklist_fields``.
    - ``places``: kode butir TOR (mis. ``I.B.1``) -> label isian yang diperiksanya, dari aturan Tim A (``KEY_RULES``).
      Diambil dari kode butirnya sendiri, bukan dari ``json_path`` bukti: Tim A mencari bukti menurut kutipan, jadi dua
      isian dengan kutipan sama (mis. "[MASKED DATA]") bisa menunjuk isian yang salah.
    - ``rab``: hasil ``parse_rab``, untuk menelusuri ``$.struktur[...]`` ke baris anggarannya.
    """

    fields: dict[str, str] = field(default_factory=dict)
    places: dict[str, str] = field(default_factory=dict)
    rab: dict[str, Any] | None = None


# Kunci metadata RAB yang namanya tidak cukup dirapikan saja.
_RAB_KEYS = {
    "kementerian": "Kementerian/Lembaga", "unit_eselon2_satker": "Unit Eselon II/Satker", "ro": "Rincian Output",
    "kro": "Klasifikasi Rincian Output",
}
_ACRONYMS = {"ro", "kro", "ta", "nip", "rab", "tor", "bas", "sbm", "kl"}
_PATH_STEP = re.compile(r"\.([A-Za-z_][A-Za-z0-9_]*)|\[(\d+)\]")
_LAST_KEY = re.compile(r"\.([A-Za-z_][A-Za-z0-9_]*)$")


def readable_key(key: str) -> str:
    """``satuan_ukur`` -> ``Satuan Ukur``, ``kode_ro`` -> ``Kode RO``."""
    key = key.strip()
    if key.lower() in _RAB_KEYS:
        return _RAB_KEYS[key.lower()]
    words = [word.upper() if word.lower() in _ACRONYMS else word.capitalize() for word in key.replace("_", " ").split()]
    return " ".join(words)


def _follow(data: Any, path: str) -> Any:
    """Nilai di ``path`` (``$.struktur[0].children[1]``), atau ``None`` bila tidak ada."""
    node, rest = data, path[1:] if path.startswith("$") else path
    for match in _PATH_STEP.finditer(rest):
        key, index = match.groups()
        try:
            node = node[key] if key is not None else node[int(index)]
        except (KeyError, IndexError, TypeError):
            return None
    return node


def _rab_place(location: dict[str, Any], rab: dict[str, Any] | None) -> str:
    path = str(location.get("json_path") or "")
    if path.startswith("$.struktur"):
        node = _follow(rab, path) if rab else None
        if not isinstance(node, dict):
            return ""
        return " ".join(str(part) for part in (str(node.get("tipe") or "").capitalize(), node.get("kode")) if part)
    heading = str(location.get("heading") or "").strip()
    match = _LAST_KEY.search(path)
    key = heading if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", heading) else (match.group(1) if match else "")
    return readable_key(key) if key else ""


def _page_number(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 1 else None


def _rab_page(location: dict[str, Any], rab: dict[str, Any] | None) -> int | None:
    """Halaman yang dicatat Tim A untuk bukti RAB: baris anggaran ``$.struktur[...]`` (kolom ``halaman`` pohon RAB), atau
    blok tanda tangan untuk bukti penandatangan (``$.metadata.penanggung_jawab`` / ``$.penandatangan``):
    ``penandatangan.tanda_tangan.halaman``, lalu ``penandatangan.nip.halaman``."""
    path = str(location.get("json_path") or "")
    if not rab:
        return None
    if path.startswith("$.struktur"):
        node = _follow(rab, path)
        return _page_number(node.get("halaman")) if isinstance(node, dict) else None
    if path.startswith(("$.metadata.penanggung_jawab", "$.penandatangan")):
        signer = rab.get("penandatangan")
        for key in ("tanda_tangan", "nip"):
            node = signer.get(key) if isinstance(signer, dict) else None
            if page := _page_number(node.get("halaman") if isinstance(node, dict) else None):
                return page
    return None


def list_quote(quote: str) -> str:
    """Kutipan yang ditulis Tim A sebagai teks JSON sebuah daftar (mis. Indikator Kinerja Kegiatan RAB:
    ``["Persentase …", "Nilai …"]``) menjadi daftar bernomor "1. … 2. …", seperti di dokumen; satu butir tanpa nomor.
    Teks lain (termasuk "[MASKED DATA]") tetap apa adanya.
    """
    if not quote.startswith("["):
        return quote
    try:
        values = json.loads(quote)
    except ValueError:
        return quote
    if not isinstance(values, list) or not all(isinstance(value, (str, int, float)) and not isinstance(value, bool) for value in values):
        return quote
    parts = [" ".join(str(value).split()) for value in values if str(value).strip()]
    if not parts:
        return quote
    return parts[0] if len(parts) == 1 else " ".join(f"{number}. {part}" for number, part in enumerate(parts, start=1))


def _evidence(row: dict[str, Any], names: Names) -> list[dict[str, Any]]:
    evidence = row.get("evidence") or {}
    quote = list_quote(str(evidence.get("quote") or row.get("evidence_quote") or "").strip())
    document = str(row.get("jenis_dokumen") or "").upper()
    if not quote or document not in ("TOR", "RAB"):
        return []
    location = evidence.get("location") or {}
    # ``json_path`` dan nama kunci mentah tidak pernah ditampilkan: hanya nama yang dapat dibaca, atau tidak ada.
    place = (names.places.get(str(row.get("kriteria_kode") or "").strip(), "") if document == "TOR"
             else _rab_place(location, names.rab))
    section = location.get("section") or place
    # Bukti RAB membawa halaman baris anggaran atau blok tanda tangannya dari Tim A. Halaman bukti lain (TOR, identitas
    # RAB) dicari aplikasi dari ``tor_halaman``/``rab_halaman``.
    page = _rab_page(location, names.rab) if document == "RAB" else None
    entry = {"dokumen": document, "bagian": str(section) if section else "", "kutipan": quote, "halaman": page}
    return [{key: value for key, value in entry.items() if value}]


# Catatan baku Tim A (``note`` di checklist_tor/checklist_rab) dalam kalimat yang dapat dibaca. Catatan lain tetap apa adanya.
_NOTES = {
    "field tor ditemukan dan memenuhi pemeriksaan keberadaan": "Informasi ini ditemukan di {dokumen}.",
    "key dan nilai ditemukan": "Informasi ini ditemukan di {dokumen}.",
    "key wajib tidak ditemukan atau nilainya kosong": "Informasi ini tidak ditemukan di {dokumen} atau isinya kosong.",
    "key ditemukan tetapi nilai/flag verifikasi belum memenuhi syarat":
        "Informasi ini ada di {dokumen}, tetapi isinya belum memenuhi syarat.",
    "nama dan jabatan wajib tersedia, serta tanda_tangan atau tanda_tangan_elektronik harus true":
        "Nama dan jabatan penanda tangan wajib tercantum, dan {dokumen} harus ditandatangani (basah atau elektronik).",
    "label nip secara eksplisit tidak ditemukan": "Label NIP tidak ditemukan.",
}
_PASSED = re.compile(r"^Kriteria \S+ terpenuhi\.\s*(?P<note>.*)$", re.S)
_MISSING = re.compile(r"^Kriteria \S+ belum terpenuhi \(\d+ bagian kurang\):\s*(?P<detail>.*?)\.?$", re.S)
_FAILED = re.compile(r"^Kriteria \S+ belum terpenuhi:\s*(?P<note>.*?)\.?$", re.S)
_FIELDS_UNMET = re.compile(r"^Field TOR tidak memenuhi syarat [^:]*:\s*(?P<codes>.*)$", re.S)
_FOCUS = re.compile(r"(?<![.!?])\s+Fokus pada:")
_FIELD_CODE = re.compile(r"(?<![\w.])I\.[A-Z](?:\.\d+)?(?![\w.])")


def _with_labels(text: str, names: Names) -> str:
    """Kode isian TOR (``I.N``) diganti labelnya (``Penerima Manfaat``); kode yang tidak dikenal dibiarkan."""
    return _FIELD_CODE.sub(lambda match: names.fields.get(match.group(0), match.group(0)), text)


def _sentence(text: str) -> str:
    text = text.strip()
    return text[:1].upper() + text[1:] + ("" if text.endswith((".", "!", "?")) else ".") if text else ""


def _note(note: str, document: str, names: Names) -> str | None:
    known = _NOTES.get(note.strip().rstrip(".").strip().lower())
    if known:
        return known.format(dokumen=document)
    unmet = _FIELDS_UNMET.match(note.strip())
    if unmet:
        return f"Informasi ini belum lengkap di {document}: {_with_labels(unmet.group('codes').strip().rstrip('.'), names)}."
    return None


def plain_reason(alasan: str, document: str, names: Names) -> str:
    """Alasan Tim A tanpa pengulangan kode butir dan tanpa istilah teknis (``Key``, ``Field TOR``, kode isian).

    Hanya bentuk kalimat baku Tim A yang diubah; alasan lain (mis. hasil pemeriksaan BAS dan SBM) tetap apa adanya.
    """
    alasan = alasan.strip()
    if (passed := _PASSED.match(alasan)) is not None:
        note = passed.group("note")
        return _note(note, document, names) or _sentence(_with_labels(note, names)) or f"Informasi ini ditemukan di {document}."
    if (missing := _MISSING.match(alasan)) is not None:
        return f"Belum lengkap: {_with_labels(missing.group('detail'), names)}."
    if (failed := _FAILED.match(alasan)) is not None:
        note = failed.group("note")
        return _note(note, document, names) or f"Belum terpenuhi: {_with_labels(note, names)}."
    return alasan


_FOCUS_PART = re.compile(r"\s*Fokus pada:\s*(?P<focus>.*?)\.?\s*$", re.S)


def _clauses(text: str) -> set[str]:
    """Klausa sebuah kalimat ("A; B"), tanpa awalan sampai titik dua pertama dan tanpa titik akhir."""
    text = text.split(":", 1)[1] if ":" in text else text
    return {part.strip().rstrip(".").strip() for part in text.split(";") if part.strip()}


def _without_repeated_focus(saran: str, alasan: str) -> str:
    """Buang "Fokus pada: ..." di akhir saran bila setiap klausanya sudah tertulis utuh di alasan.

    Saran yang tersisa kosong tidak dibuang. Klausa dibandingkan utuh, jadi "Rincian Output tidak terdeteksi" tidak
    dianggap sama dengan "Klasifikasi Rincian Output tidak terdeteksi".
    """
    match = _FOCUS_PART.search(saran)
    focus = _clauses(match.group("focus")) if match else set()
    if not focus or not focus <= _clauses(alasan):
        return saran
    return saran[:match.start()].strip() or saran


def _detail(title: str | None, headers: Any, rows: Any) -> dict[str, Any] | None:
    """Satu tabel rincian: kolom teknis dibuang, hasil per baris memakai istilah aplikasi, paling banyak ``MAX_DETAIL_ROWS`` baris."""
    if not isinstance(headers, list) or not isinstance(rows, list):
        return None
    keep = [index for index, name in enumerate(headers) if str(name) not in _DETAIL_DROPPED]
    result_column = next((index for index in keep if str(headers[index]) == "Hasil"), None)

    def cell(index: int, row: Any) -> str:
        value = row[index] if isinstance(row, (list, tuple)) and index < len(row) else ""
        text = "" if value is None else str(value)
        return _DETAIL_RESULT.get(text.upper(), text) if index == result_column else indonesian_numbers(text)

    table: dict[str, Any] = {"title": title, "headers": [_DETAIL_RENAMED.get(str(headers[i]), str(headers[i])) for i in keep],
                             "rows": [[cell(i, row) for i in keep] for row in rows[:MAX_DETAIL_ROWS]]}
    if len(rows) > MAX_DETAIL_ROWS:
        table["total_rows"] = len(rows)
    return table


def detail_table(row: dict[str, Any], references: dict[str, str | None] | None = None) -> dict[str, Any] | None:
    """Tabel rincian butir IV.B-D: ``{title, reference, tables: [{title, headers, rows, total_rows?}]}``; butir lain ``None``."""
    code = str(row.get("kriteria_kode") or "").strip()
    prefix = next((key for key in _DETAIL_TITLES if code.startswith(key)), None)
    if prefix is None:
        return None
    if prefix == "IV.D":
        tables = [_detail(_IV_D_TABLES[0], row.get("detail_headers"), row.get("detail_rows")),
                  _detail(_IV_D_TABLES[1], row.get("summary_headers"), row.get("summary_rows"))]
    else:
        rows = row.get("detail_rows")
        if prefix == "IV.C":  # judul SBM dipendekkan, catatan pencocokan internal dibuang
            rows = sbm_text.clean_rows(row.get("detail_headers"), rows)
        tables = [_detail(None, row.get("detail_headers"), rows)]
    tables = [table for table in tables if table is not None]
    if not tables:
        return None
    return {"title": _DETAIL_TITLES[prefix], "reference": (references or {}).get(prefix), "tables": tables}


def detail_references(tima: SimpleNamespace, rab: dict[str, Any] | None) -> dict[str, str | None]:
    """Dokumen acuan tabel rincian. SBM mengikuti tahun anggaran RAB, dengan aturan pemilihan tahun milik Tim A."""
    sbm = None
    try:
        year = tima.crab.parse_tahun(((rab or {}).get("metadata") or {}).get("tahun_anggaran"))
        if year:
            sbm_year = tima.crab.resolve_tahun_sbm(year)
            sbm = f"Standar Biaya Masukan TA {sbm_year} ({tima.crab.SBM_CONFIG[sbm_year]['dasar']})"
    except Exception:  # hanya label tabel rincian; hasil pemeriksaan tidak bergantung padanya
        logger.warning("Dasar SBM untuk tabel rincian tidak dapat ditentukan", exc_info=True)
    return {"IV.B": _BAS_REFERENCE, "IV.C": sbm, "IV.D": sbm}


def format_item(row: dict[str, Any], names: Names | None = None, references: dict[str, str | None] | None = None) -> dict[str, Any]:
    """Satu baris pemeriksaan Tim A sebagai butir ``format_check``."""
    names = names or Names()
    code = str(row["kriteria_kode"]).strip()
    document = str(row.get("jenis_dokumen") or "").upper() or "dokumen"
    status = _STATUS.get(str(row.get("status")).upper(), ERROR_STATUS)
    # Teks checklist kadang terpotong baris atau berspasi ganda di tengah kalimat.
    alasan = " ".join(plain_reason(str(row.get("alasan") or ""), document, names).split())
    # Tim A menyambung "Fokus pada: ..." ke saran tanpa titik di antaranya.
    saran = " ".join(_FOCUS.sub(". Fokus pada:", _with_labels(str(row.get("feedback") or "").strip(), names)).split())
    if code.startswith("IV.C"):
        headers, rows = row.get("detail_headers"), row.get("detail_rows")
        alasan = sbm_text.reason(alasan, headers, rows)
        if str(row.get("status")).upper() == "MANUAL" and sbm_text.manual_counts(headers, rows):
            # Tidak ada yang melebihi batas, tetapi ada item yang tidak dapat dicocokkan otomatis: bukan galat proses,
            # melainkan item yang perlu diperiksa dan dilengkapi uraiannya.
            status = _STATUS["TIDAK"]
            saran = f"{sbm_text.MANUAL_ADVICE} {saran}".strip()
    item: dict[str, Any] = {"item_code": code, "status": status, "alasan": alasan, "bukti": _evidence(row, names)}
    saran = _without_repeated_focus(saran, item["alasan"])
    if document == "RAB":  # pemeriksaan RAB Tim A menulis nominal dengan format Inggris ("Rp27,989,000", "48.26%")
        item["alasan"], saran = indonesian_numbers(item["alasan"]), indonesian_numbers(saran)
    if saran and status == _STATUS["TIDAK"]:
        item["saran"] = saran
    if rincian := detail_table(row, references):
        item["rincian"] = rincian
    return item


def format_check(tor_rows: list[dict[str, Any]] | None, rab_rows: list[dict[str, Any]] | None, version: str,
                 names: Names | None = None, references: dict[str, str | None] | None = None) -> dict[str, Any]:
    """``format_check`` dari baris TOR dan RAB. Butir I.M-I.R tidak dimasukkan: itu dinilai LLM aplikasi.

    ``references``: dokumen acuan tabel rincian per butir (``detail_references``).
    """
    llm_codes = set(TIM_A_CRITERIA)
    items = [format_item(row, names) for row in (tor_rows or []) if row.get("kriteria_kode") not in llm_codes]
    items += [format_item(row, names, references) for row in (rab_rows or [])]
    seen: set[str] = set()
    unique = []
    for item in items:  # kontrak: tiap kode muncul sekali
        if item["item_code"] not in seen:
            seen.add(item["item_code"])
            unique.append(item)
    return {"ruleset_version": version, "items": unique, "peringatan": []}


# ---------------------------------------------------------------------------
# extract()
# ---------------------------------------------------------------------------

def bas_info(path: Path) -> dict[str, dict[str, Any]]:
    """``BAS_INFO`` seperti yang dibangun ``checklist_rab`` saat diimpor (kode 6 digit -> uraian, rusak)."""
    kep = json.loads(path.read_text(encoding="utf-8-sig"))
    info: dict[str, dict[str, Any]] = {}
    for segment in kep.get("segments", []):
        for row in segment.get("rows", []):
            code = str(row.get("kode_akun", "")).strip()
            if len(code) == 6 and code.isdigit() and code not in info:
                uraian = str(row.get("uraian_akun", "") or "").strip()
                info[code] = {"uraian": uraian, "rusak": (not uraian) or ("code_without_name" in row.get("flags", []))}
    return info


def _numbered(crab: Any, path: Path) -> Path:
    """JSON SBM bernomor lengkap ("31.1.a", bukan "a") untuk kolom No SBM; berkas asli bila salinannya gagal dibuat."""
    try:
        return sbm_numbers.numbered_copy(path, Path(crab.KATALOG_DIR))
    except Exception:  # hanya tampilan nomor; pemeriksaan tetap berjalan dengan berkas aslinya
        logger.exception("Salinan SBM bernomor lengkap untuk %s gagal dibuat; dipakai berkas aslinya", path.name)
        return path


def use_reference_tables(crab: Any, tables: list[TableFile] | None) -> None:
    """Pakai tabel SBM/BAS *tables* di ``checklist_rab`` (``None``: biarkan yang sedang dipakai).

    ``checklist_rab`` membaca tabel saat diimpor ke ``SBM_CONFIG``, ``NEGARA_USD_BY_TAHUN``, dan ``BAS_INFO``; isinya
    diganti di tempat (objek yang sama, karena fungsi Tim A merujuknya sebagai global). Katalog SBM dibangun ulang
    otomatis karena checksum berkasnya berbeda. Berkas versi ROCAN yang hilang dari storage diganti tabel bawaan.
    """
    if tables is None:
        return
    chosen = []
    for table in tables:
        if not table.path.is_file():
            logger.error("Berkas tabel acuan %s %s tidak ada; dipakai tabel bawaan", table.table_type, table.fiscal_year or "")
            table = builtin_for(table.table_type, table.fiscal_year)
        if table is not None:
            chosen.append(table)
    state = tuple((table.table_type, table.fiscal_year, str(table.path), table.legal_basis) for table in chosen)
    if getattr(crab, "_app_reference_tables", None) == state:
        return
    sbm = {table.fiscal_year: {"path": _numbered(crab, table.path), "dasar": table.legal_basis}
           for table in chosen if table.table_type == "sbm"}
    crab.SBM_CONFIG.clear()
    crab.SBM_CONFIG.update(sbm)
    crab._SBM_CACHE.clear()
    crab.NEGARA_USD_BY_TAHUN.clear()
    for year, config in sbm.items():
        try:
            crab.NEGARA_USD_BY_TAHUN[year] = crab.bangun_negara_usd(config["path"])
        except Exception:
            logger.exception("Indeks negara SBM %s gagal dibangun", year)
            crab.NEGARA_USD_BY_TAHUN[year] = {}
    bas = next((table for table in chosen if table.table_type == "bas"), None)
    if bas is not None:
        crab.BAS_INFO.clear()
        crab.BAS_INFO.update(bas_info(bas.path))
    crab._app_reference_tables = state


def extract_documents(tor_path: str, rab_path: str, tables: list[TableFile] | None = None) -> dict[str, Any]:
    """Isi ``extract()``: ekstraksi TOR dan RAB serta pemeriksaan berbasis aturan Tim A."""
    warnings: list[str] = []
    with _LOCK:
        tima = _load()
        use_reference_tables(tima.crab, tables)
        work = tempfile.mkdtemp(prefix="tima-")
        try:
            tor, tor_rows, fields, pages, tim_a = _extract_tor(tima, tor_path, work, warnings)
            rab, rab_rows = _extract_rab(tima, rab_path, warnings)
            names = names_for(fields, tima.ctor.KEY_RULES.get("TOR", {}), rab)
            references = detail_references(tima, rab)
        finally:
            shutil.rmtree(work, ignore_errors=True)
    if tor is None and rab is None:
        raise ExtractionFailed("Ekstraksi TOR dan RAB gagal: " + "; ".join(warnings))
    version = (f"tima-rules ({tima.common.RULES_VERSION}); checklist TOR {tima.ctor.PIPELINE_VERSION}; "
               f"checklist RAB {tima.crab.PIPELINE_VERSION}; ekstraktor TOR {tima.tor.EXTRACTOR_VERSION}; parser RAB {tima.rab.PARSER_VERSION}")
    result = {
        "schema_version": SCHEMA_VERSION, "tor": tor, "rab": rab,
        "format_check": format_check(tor_rows, rab_rows, version, names, references) if (tor_rows or rab_rows) else None,
        "extraction_path": "team1", "warnings": warnings,
    }
    identity = identity_from(fields)
    if identity:
        result["identitas"] = identity
    if pages:
        result["tor_halaman"] = pages
    if rab is not None and (rab_pages := rab_page_texts(rab_path)):
        result["rab_halaman"] = rab_pages
    if tim_a:
        result["tim_a"] = tim_a
    return result


def _describe_tor_figures(extractor: Any, doc: dict[str, Any], path: str, warnings: list[str]) -> dict[str, Any]:
    if not settings.VLM_ENDPOINT_URL:
        return doc

    try:
        if not extractor.figures_to_describe(doc):
            return doc
        headers = {"User-Agent": "AITF-TOR-RAB-Reviewer/1.0"}
        if settings.VLM_API_KEY:
            headers["Authorization"] = f"Bearer {settings.VLM_API_KEY}"
        with httpx.Client(timeout=settings.VLM_TIMEOUT_SECONDS, headers=headers) as client:
            vlm = RemoteFigureVLM(client, settings.VLM_ENDPOINT_URL, settings.VLM_MODEL_ID, extractor.DESC_PROMPT)
            enriched = extractor.describe_figures(doc, path, vlm)
    except Exception:
        logger.warning("Deskripsi gambar TOR gagal; hasil ekstraksi teks tetap dipakai", exc_info=True)
        warnings.append("TOR: deskripsi gambar dengan VLM gagal; hasil ekstraksi teks tetap dipakai.")
        return doc

    failed = (enriched.get("vlm") or {}).get("failed") or []
    if failed:
        warnings.append(f"TOR: VLM tidak berhasil mendeskripsikan {len(failed)} gambar.")
    return enriched


UNTITLED = "Awal dokumen"


def readable_title(title: str, source_file: str) -> str:
    """Judul dokumen untuk bagian TOR sebelum judul pertama.

    Bila ekstraktor tidak menemukan judul di halaman 1, ia memakai nama berkas. Berkas yang dibaca adalah salinan
    sementara (``tmpab12cd.pdf``), sehingga nama itu tidak bermakna bagi model maupun pengguna.
    """
    return UNTITLED if title.strip() == Path(source_file).stem else title


def _records(tima: SimpleNamespace, doc: dict[str, Any]) -> list[dict[str, Any]]:
    title, _ = tima.tor.document_title(doc)
    return tima.tor.to_llm_records(doc, title=readable_title(title, doc["source"]["file"]))


def tim_a_material(trc: Any, doc: dict[str, Any]) -> dict[str, Any]:
    """``tim_a`` di keluaran ``extract()``: bahan penilaian I.M-I.R dari pipeline Tim A (``tor_rab_checklist``).

    - ``unit``: unit yang dikirim Tim A ke model, ``{"kode": [...], "pesan": <pesan user>}``. Pesan I.Q tanpa blok
      "Data Pembanding RAB": alokasi dana RAB ditambahkan aplikasi saat menilai (``review.tim_a``).
    - ``butir``: per kode I.M.1-I.R, ``label``, ``label_ditemukan``, ``ada``, ``terisi``, ``di_dalam_induk``; dipakai
      aturan gabungan Tim A (``merge_results``): butir tanpa judul atau tanpa isi diputus aturan, bukan model.
    - ``biaya_tor``: total biaya di bagian Biaya TOR (``total_tor``), atau ``None`` bila tidak dapat dipastikan.
    """
    units, recs = trc.build_units(doc, None, None)
    rab_tail = trc.rab_block(None)
    out_units = []
    for unit in units:
        message = unit["messages"][1]["content"]
        if "I.Q" in unit["codes"]:
            if not message.endswith(rab_tail):
                raise ValueError("Pesan I.Q Tim A tidak diakhiri blok Data Pembanding RAB")
            message = message[: -len(rab_tail)]
        out_units.append({"kode": list(unit["codes"]), "pesan": message})
    fields = {code: {"label": str(rec.get("label") or code), "label_ditemukan": bool(rec.get("label_found")),
                     "ada": bool(rec.get("present")), "terisi": bool(str(rec.get("context") or "").strip()),
                     "di_dalam_induk": rec.get("di_dalam_induk") if isinstance(rec.get("di_dalam_induk"), bool) else None}
              for code, rec in recs.items()}
    cost = trc.total_tor(recs["I.Q"].get("context") or "") if "I.Q" in recs else None
    return {"unit": out_units, "butir": fields, "biaya_tor": cost}


# Butir aturan TOR yang lolos hanya bila judul/label isiannya juga terdeteksi. ``checklist_tor`` Tim A melonggarkan
# I.S.1 (cukup isi ada), sedangkan aturan gabungan Tim A (``merge_results``) mensyaratkan label untuk I.S.1 dan I.S.2;
# butir klien I.S.1 mencakup keduanya.
LABEL_REQUIRED = {"I.S.1": ("I.S.1", "I.S.2")}


def require_labels(rows: list[dict[str, Any]], fields: dict[str, Any]) -> list[dict[str, Any]]:
    """Baris yang lolos tetapi label isiannya tidak terdeteksi menjadi tidak lolos, dengan kalimat Tim A."""
    records = (fields or {}).get("fields") or {}
    for row in rows:
        codes = LABEL_REQUIRED.get(str(row.get("kriteria_kode") or "").strip())
        if not codes or str(row.get("status") or "").upper() != "LOLOS":
            continue
        unlabelled = [str(records[code].get("label") or code) for code in codes
                      if isinstance(records.get(code), dict) and records[code].get("label_found") is not True]
        if not unlabelled:
            continue
        labels = " dan ".join(unlabelled)
        row.update(status="TIDAK", alasan=f"Isi {labels} ditemukan, tetapi label/judulnya tidak terdeteksi secara eksplisit.",
                   feedback=f"Cantumkan label/judul {labels} secara eksplisit.", catatan="label tidak terdeteksi")
    return rows


def require_standard_nip(rows: list[dict[str, Any]], fields: dict[str, Any], trc: Any) -> list[dict[str, Any]]:
    """I.T.1 lolos hanya bila setiap NIP berisi 18 digit; NIP tersamar ("Masked") lolos karena isinya tidak bisa diperiksa.

    Aturan gabungan Tim A (``merge_results``, ``_nip_invalid``) mewajibkannya untuk I.T, sama dengan III.L di RAB;
    ``checklist_tor`` cukup memeriksa NIP ada. Kalimat alasan dan saran sama dengan milik Tim A.
    """
    record = ((fields or {}).get("fields") or {}).get("I.T")
    bad = trc._nip_invalid(str(record.get("value") or "")) if isinstance(record, dict) else []
    if not bad:
        return rows
    for row in rows:
        if str(row.get("kriteria_kode") or "").strip() == "I.T.1" and str(row.get("status") or "").upper() == "LOLOS":
            row.update(status="TIDAK", alasan=f"Label NIP ditemukan, tetapi NIP tidak standar: {'; '.join(bad)}. NIP harus 18 digit.",
                       feedback="Periksa dan perbaiki NIP penanggung jawab agar berjumlah 18 digit.", catatan="NIP tidak 18 digit")
    return rows


def _extract_tor(tima: SimpleNamespace, path: str, work: str, warnings: list[str]):
    """``(bagian, baris pemeriksaan, isian, teks per halaman, bahan Tim A)``; isian = keluaran ``checklist_fields``."""
    try:
        doc = tima.tor.extract_pdf(path, work, write=False)
        doc = _describe_tor_figures(tima.tor, doc, path, warnings)
        sections = tor_sections(tima.tor.llm_sections(doc), _records(tima, doc))
        if doc.get("status") and doc["status"] != "ok":
            warnings.append(f"TOR: status ekstraksi {doc['status']}; hasilnya perlu dicek")
        if not sections:
            warnings.append("TOR: tidak ada bagian yang terbaca")
            return None, None, None, None, None
    except Exception as exc:  # satu dokumen gagal tidak boleh menggagalkan dokumen lain
        logger.exception("Ekstraksi TOR gagal")
        warnings.append(f"TOR gagal diekstrak: {_short(exc)}")
        return None, None, None, None, None
    rows = fields = None
    try:
        fields = tima.tor.checklist_fields(doc)
        rows = require_standard_nip(require_labels(tima.ctor.evaluate_document(fields, Path(path).name), fields), fields, tima.trc)
    except Exception as exc:
        logger.exception("Pemeriksaan aturan TOR gagal")
        warnings.append(f"Pemeriksaan aturan TOR gagal: {_short(exc)}")
    tim_a = None
    try:
        tim_a = tim_a_material(tima.trc, doc)
    except Exception as exc:  # tanpa bahan ini, Tim A dinilai dengan prompt susunan aplikasi
        logger.exception("Bahan penilaian Tim A gagal disusun")
        warnings.append(f"TOR: bahan penilaian Tim A gagal disusun, prompt susunan aplikasi dipakai: {_short(exc)}")
    try:
        pdf_texts = pdf_page_texts(path)
    except Exception:  # halaman hanya untuk tombol "Lihat hal."; tanpa teks PDF, blok ekstraktor dipakai
        logger.exception("Teks per halaman TOR tidak terbaca dari PDF")
        pdf_texts = None
    return sections, rows, fields, tor_pages(doc, pdf_texts), tim_a


def _block_text(block: dict[str, Any]) -> str:
    if block.get("type") == "table":
        return " ".join(str(cell.get("text") or "") for cell in block.get("cells") or [] if isinstance(cell, dict))
    if block.get("type") == "figure" and block.get("description_source") == "vlm":
        texts = " | ".join(block.get("text_in_image") or [])
        return "\n".join(part for part in (block.get("description"), texts) if part)
    return str(block.get("text") or "") if block.get("type") in ("heading", "paragraph", "textbox") else ""


def pdf_page_texts(path: str) -> dict[int, str]:
    """Teks setiap halaman fisik langsung dari lapisan teks PDF (``pdfplumber``, dependensi ekstraktor Tim A)."""
    import pdfplumber

    with pdfplumber.open(path) as pdf:
        return {number: page.extract_text() or "" for number, page in enumerate(pdf.pages, start=1)}


def rab_page_texts(path: str) -> list[dict[str, Any]] | None:
    """Teks RAB per halaman fisik dari lapisan teks PDF, untuk mencari halaman kutipan bukti RAB yang tidak dicatat
    Tim A (identitas, penandatangan). ``None`` bila PDF tidak terbaca atau tidak berteks (hasil scan)."""
    try:
        texts = pdf_page_texts(path)
    except Exception:
        logger.warning("Teks halaman PDF RAB tidak dapat dibaca; halaman bukti identitas RAB tidak dicari", exc_info=True)
        return None
    return [{"halaman": page, "teks": text} for page, text in sorted(texts.items()) if text.strip()] or None


def tor_pages(doc: dict[str, Any], pdf_texts: dict[int, str] | None = None) -> list[dict[str, Any]] | None:
    """Teks TOR per halaman fisik, untuk mencari halaman setiap kutipan bukti.

    Gunakan teks asli halaman PDF bila tersedia, bersama deskripsi VLM dari gambar pada halaman tersebut.
    Halaman tanpa lapisan teks memakai blok ekstraktor sebagai cadangan.
    """
    texts: dict[int, list[str]] = {}
    figures: dict[int, list[str]] = {}
    for block in doc.get("blocks") or []:
        text = _block_text(block).strip() if isinstance(block, dict) else ""
        if not text:
            continue
        is_figure = block.get("type") == "figure"
        pages = [block.get("page")] if is_figure else block.get("pages") or [block.get("page")]
        for page in pages:
            if isinstance(page, int) and not isinstance(page, bool) and page >= 1:
                texts.setdefault(page, []).append(text)
                if is_figure:
                    figures.setdefault(page, []).append(text)
    from_blocks = {page: "\n".join(parts) for page, parts in texts.items()}
    from_pdf = {page: "\n".join([text, *figures.get(page, [])]) for page, text in (pdf_texts or {}).items() if text.strip()}
    merged = {**from_blocks, **from_pdf}
    return [{"halaman": page, "teks": text} for page, text in sorted(merged.items())] or None


# Isian identitas Tim A (``checklist_fields``) -> kunci ``identitas`` di keluaran ``extract()``.
_IDENTITY_FIELDS = {"I.C": "program", "I.F": "kegiatan", "I.I": "klasifikasi_rincian_output", "I.J": "rincian_output",
                    "I.K": "volume", "I.L": "satuan"}


def identity_from(fields: dict[str, Any] | None) -> dict[str, str] | None:
    """Identitas RO yang tertulis di TOR, untuk prompt LLM Tim B. Hanya isian yang ada dan berisi; ``None`` bila tidak ada."""
    entries = (fields or {}).get("fields") or {}
    identity = {}
    for code, key in _IDENTITY_FIELDS.items():
        entry = entries.get(code)
        value = str(entry.get("value") or "").strip() if isinstance(entry, dict) and entry.get("present") else ""
        if value:
            identity[key] = value
    return identity or None


def names_for(fields: dict[str, Any] | None, key_rules: dict[str, list[str]], rab: dict[str, Any] | None) -> Names:
    """``Names`` dari isian TOR (``{"fields": {kode: {label, ...}}}``), aturan kode butir -> isian, dan RAB."""
    labels = {code: str(entry.get("label") or "").strip()
              for code, entry in ((fields or {}).get("fields") or {}).items() if isinstance(entry, dict)}
    labels = {code: label for code, label in labels.items() if label}
    places = {code: ", ".join(labels[key] for key in keys if key in labels) for code, keys in key_rules.items()}
    return Names(fields=labels, places={code: place for code, place in places.items() if place}, rab=rab)


def _checklist_input(tima: SimpleNamespace, result: dict[str, Any]) -> dict[str, Any]:
    """Hasil ``parse_rab`` ditambah ``metadata.penanggung_jawab`` dari ``compact_rab`` milik Tim A.

    Checklist RAB (III.K tanda tangan, III.L NIP) membaca nama, jabatan, ``tanda_tangan``, ``nip``, ``nip_ada`` dan
    ``nip_valid`` dari ``metadata.penanggung_jawab``, yang hanya dibuat ``compact_rab``. ``parse_rab`` menaruh data yang
    sama di ``penandatangan``, sehingga tanpa ini kedua butir selalu TIDAK walau NIP dan tanda tangannya terbaca.
    Seluruh metadata lain tetap dari hasil penuh: bentuk ringkas membuang sebagian kunci (mis. ``kode_ro_lengkap``).
    """
    signer = ((tima.rab.compact_rab(result).get("metadata") or {}).get("penanggung_jawab"))
    if not signer:
        return result
    return {**result, "metadata": {**(result.get("metadata") or {}), "penanggung_jawab": signer}}

@dataclass(frozen=True)
class IdentityField:
    """Isian identitas RAB yang wajib tertulis di blok "label : isi" di atas tabel anggaran."""

    key: str  # kunci ``metadata`` yang diisi ekstraktor hanya dari identitas
    name: str  # nama untuk alasan
    short: str  # singkatan di depan kode tabel
    table_keys: tuple[str, ...]  # kunci yang diisi dari baris tabel anggaran (untuk alasan)


# ``checklist_rab`` Tim A meloloskan III.F.1/III.G.1 bila ``kode_kro``/``kode_ro`` terisi, padahal ekstraktornya mengisi
# kode itu dari baris tabel anggaran (``4489.EBD``, ``4489.EBD.955``) sedangkan ``kro``/``ro`` sengaja hanya dari identitas.
IDENTITY_FIELDS = {
    "III.F.1": IdentityField("kro", "Klasifikasi Rincian Output", "KRO", ("kro_tabel",)),
    "III.G.1": IdentityField("ro", "Rincian Output", "RO", ("ro_tabel", "kode_ro_lengkap")),
}


def _in_table(spec: IdentityField, metadata: dict[str, Any]) -> str:
    """Isian itu seperti tertulis di tabel anggaran, bila ada."""
    for key in spec.table_keys:
        if str(metadata.get(key) or "").strip():
            return str(metadata[key]).strip()
    if spec.key == "kro" and metadata.get("kode_kro"):  # tanpa baris KRO tersimpan: kode kegiatan + kode KRO
        return ".".join(str(part) for part in (metadata.get("kode_kegiatan"), metadata["kode_kro"]) if part)
    return ""


def require_identity_fields(rows: list[dict[str, Any]], result: dict[str, Any], crab: Any) -> list[dict[str, Any]]:
    """III.F.1 (KRO) dan III.G.1 (RO) hanya lolos bila isiannya tercantum di identitas RAB.

    RAB tanpa baris "Klasifikasi Rincian Output" atau "Rincian Output" di identitasnya dinilai tidak memuat informasi
    itu, walaupun kodenya muncul di tabel anggaran.
    """
    metadata = (result or {}).get("metadata") or {}
    rules = {item.get("kriteria_kode"): item for item in ((getattr(crab, "rules_by_code", {}) or {}).get("III") or {}).get("items", [])}
    for row in rows:
        code = str(row.get("kriteria_kode") or "").strip()
        spec = IDENTITY_FIELDS.get(code)
        if spec is None or str(row.get("status") or "").upper() != "LOLOS" or str(metadata.get(spec.key) or "").strip():
            continue
        in_table = _in_table(spec, metadata)
        alasan = f"{spec.name} tidak dicantumkan di bagian identitas RAB" + (
            f"; {spec.short} {in_table} hanya tercantum di tabel anggaran." if in_table else ".")
        feedback = str((rules.get(code) or {}).get("feedback_revisi") or f"Tambahkan informasi {spec.name} pada bagian identitas RAB.")
        row.update(status="TIDAK", alasan=alasan, feedback=feedback, catatan=f"{spec.name.lower()} tidak ada di identitas",
                   evidence={}, evidence_quote="")
    return rows


def fresh_exchange_rate(crab: Any) -> None:
    """Kurs USD/IDR (uang harian luar negeri) diambil lagi untuk RAB berikutnya.

    ``checklist_rab`` menyimpan kurs di ``_KURS`` "sekali per run": untuk skrip Tim A itu satu kali jalan, tetapi worker
    aplikasi hidup berhari-hari, sehingga kurs tidak pernah diperbarui dan satu kegagalan jaringan membuat semua item
    luar negeri berikutnya perlu dicek manual sampai worker dimulai ulang. Kurs hanya diambil bila RAB memuat item luar negeri.
    """
    cache = getattr(crab, "_KURS", None)
    if isinstance(cache, dict):
        cache.clear()


def _extract_rab(tima: SimpleNamespace, path: str, warnings: list[str]):
    try:
        result = tima.rab.parse_rab(Path(path), detect_sig=True)
        if result.get("multi_rab"):
            count = len(result["rab"])
            warnings.append(f"RAB: berkas memuat {count} RAB; yang dinilai hanya RAB pertama")
            result = result["rab"][0]
    except Exception as exc:
        logger.exception("Ekstraksi RAB gagal")
        warnings.append(f"RAB gagal diekstrak: {_short(exc)}")
        return None, None
    result = refine_rab(tima.refine, result, warnings, refine_client())
    rows = None
    try:
        fresh_exchange_rate(tima.crab)
        rows = require_identity_fields(tima.crab.evaluate_document(_checklist_input(tima, result), Path(path).name),
                                       result, tima.crab)
    except Exception as exc:
        logger.exception("Pemeriksaan aturan RAB gagal")
        warnings.append(f"Pemeriksaan aturan RAB gagal: {_short(exc)}")
    return result, rows
