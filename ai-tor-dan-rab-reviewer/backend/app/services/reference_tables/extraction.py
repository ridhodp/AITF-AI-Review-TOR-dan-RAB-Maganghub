"""Ekstraksi PDF SBM/BAS dengan ekstraktor Tim A, ditambah peringatan yang mudah dipahami ROCAN.

Ekstraktor (``third_party/tima/tabel_acuan``) dipakai apa adanya; di sini hanya:
- SBM: ``sbm_extractor.extract`` dengan nomor halaman (untuk peringatan dan tampilan), lalu nomor halaman dibuang dari
  JSON yang dibaca ``checklist_rab`` (kunci ``_halaman`` tidak dikenalnya).
- BAS: ``ekstrak_segmen_beban`` dengan segmen **Belanja** (bawaannya Beban, yang uraiannya "Beban …" sehingga hampir
  semua akun RAB dinilai tidak sesuai) dan ``--fix-ocr``, ditambah koreksi OCR di ``bas_ocr``.
- Istilah teknis audit ekstraktor diterjemahkan menjadi peringatan: apa masalahnya, di mana, dan apa yang perlu dicek.

Kedua ekstraktor menghentikan proses dengan ``sys.exit`` bila PDF tidak bisa dibaca; ``SystemExit`` ditangkap di sini
agar tidak mematikan worker.
"""
from __future__ import annotations

import importlib.util
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any, Iterator

from app.services.reference_tables import bas_ocr

EXTRACTOR_DIR = Path(__file__).resolve().parents[3] / "third_party" / "tima" / "tabel_acuan"
BAS_SECTION = "BELANJA"
MAX_LOCATIONS = 50  # lokasi per peringatan yang disimpan; sisanya cukup dihitung di ``jumlah``

_modules: dict[str, ModuleType] = {}


class ExtractionError(Exception):
    """Ekstraksi gagal; pesannya ditampilkan ke ROCAN."""


@dataclass
class Extracted:
    data: dict[str, Any]  # JSON yang dibaca checklist_rab
    rows: list[dict[str, Any]]  # [{"values": {...}, "source_page": int | None}] untuk tampilan isi tabel
    warnings: list[dict[str, Any]] = field(default_factory=list)


def _module(name: str) -> ModuleType:
    """Muat modul ekstraktor dari berkasnya tanpa menambah ``sys.path``."""
    if name not in _modules:
        spec = importlib.util.spec_from_file_location(f"tima_tabel_acuan_{name}", EXTRACTOR_DIR / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module  # dataclass di modul itu mencari modulnya lewat sys.modules
        spec.loader.exec_module(module)
        _modules[name] = module
    return _modules[name]


def _warning(code: str, title: str, explanation: str, places: list[tuple[str, int | None]]) -> dict[str, Any]:
    pages = sorted({page for _, page in places if page})
    unique = list(dict.fromkeys(place for place, _ in places if place))
    return {"kode": code, "judul": title, "penjelasan": explanation, "jumlah": len(places),
            "lokasi": unique[:MAX_LOCATIONS], "halaman": pages[:MAX_LOCATIONS]}


# ---------------------------------------------------------------------------
# SBM
# ---------------------------------------------------------------------------

_CHILD_KEYS = ("bagian_2", "sub_bagian", "rincian", "bagian")
_LABEL_KEYS = ("judul", "uraian", "provinsi", "negara", "perwakilan", "perwakilan_ri")

# Kategori audit ``sbm_extractor.audit`` → (kode, judul, penjelasan).
_SBM_ISSUES = {
    "node tanpa nilai & tanpa anak": (
        "judul_tanpa_tarif", "Judul tanpa tarif",
        "Butir ini terbaca sebagai judul, tetapi tidak ada tarif di bawahnya. Tarif yang seharusnya berada di bawahnya "
        "mungkin terbaca sebagai daftar terpisah, sehingga pemeriksaan IV.C tidak bisa membedakannya (mis. tarif per "
        "jabatan). Cocokkan dengan PDF sebelum mengaktifkan."),
    "besaran kosong": (
        "tarif_tidak_terbaca", "Tarif tidak terbaca sebagai angka",
        "Pemeriksaan IV.C melewati tarif ini. Cocokkan dengan PDF sebelum mengaktifkan."),
    "satuan kosong": (
        "satuan_kosong", "Satuan tarif tidak terbaca",
        "Satuan (mis. OJ, OH, OK) tidak terbaca, sehingga pemeriksaan IV.C tidak bisa memastikan satuan di RAB sama "
        "dengan SBM."),
    "label kosong": (
        "nama_kosong", "Nama butir tidak terbaca",
        "Pemeriksaan IV.C tidak bisa memadankan uraian RAB ke butir ini."),
}
_SBM_ISSUES["besaran teks"] = (
    "tarif_keterangan", "Tarif berupa keterangan, bukan angka",
    "Besaran butir ini terbaca sebagai keterangan (mis. \"Sesuai tarif berlaku\"), jadi pemeriksaan IV.C tidak "
    "membandingkan angkanya. Pastikan memang begitu di PDF.")
_SBM_ISSUES["judul kosong"] = _SBM_ISSUES["label kosong"]
_NUMBERING = (
    "penomoran", "Penomoran butir tidak biasa",
    "Nomor butir tercetak ganda, tidak berurutan, atau tampak salah cetak di PDF. Ekstraktor menempatkannya menurut "
    "posisinya; pastikan letaknya benar.")
_QUOTED = re.compile(r"'([^']+)'")


@dataclass
class _Node:
    path: tuple[str, ...]  # nomor tiap tingkat, tanpa tingkat tak bernomor (sama dengan lokasi audit Tim A)
    labels: tuple[str, ...]
    node: dict[str, Any]
    page: int | None

    @property
    def where(self) -> str:
        return "/".join(self.path) or "-"


def _label(node: dict[str, Any]) -> str:
    return next((node[key] for key in _LABEL_KEYS if isinstance(node.get(key), str)), "")


def _sbm_nodes(data: dict[str, Any]) -> Iterator[_Node]:
    def walk(node: dict[str, Any], path: tuple[str, ...], labels: tuple[str, ...], page: int | None, top: bool) -> Iterator[_Node]:
        number = node.get("no") if node.get("no") is not None else node.get("kode")
        path = path + (str(number),) if number is not None else path
        # Judul lampiran (tingkat teratas tanpa nomor) sama untuk semua tarif; tidak ikut jalur uraian.
        labels = labels if top and number is None else labels + (_label(node),)
        page = node.get("_halaman") or page
        yield _Node(path, labels, node, page)
        for key in _CHILD_KEYS:
            for child in node.get(key) or []:
                if isinstance(child, dict):
                    yield from walk(child, path, labels, page, False)

    for lampiran in data.get("lampiran", []):
        for key in ("bagian_1", "bagian"):
            for node in lampiran.get(key) or []:
                yield from walk(node, (), (), None, True)


def full_number(path: tuple[str, ...]) -> str:
    """Nomor lengkap: nomor lokal (``b``, ``1``) digabung dengan nomor induk terdekat (``9.1.b``, ``28.1.1``)."""
    if not path:
        return ""
    if len(path) == 1 or "." in path[-1]:
        return path[-1]
    return f"{path[-2]}.{path[-1]}"


def _rupiah(value: Any) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return str(value)
    text = f"{value:,.2f}".rstrip("0").rstrip(".") if isinstance(value, float) and not value.is_integer() else f"{int(value):,}"
    return text.replace(",", "_").replace(".", ",").replace("_", ".")


def format_amount(value: Any, prefix: str = "") -> str:
    """Besaran untuk tampilan: angka format Indonesia; kolom (HALFDAY, FULLDAY, …) dipisah titik tengah."""
    if isinstance(value, dict):
        return " · ".join(format_amount(inner, f"{prefix}{key} › " if isinstance(inner, dict) else f"{prefix}{key}: ")
                          for key, inner in value.items())
    return f"{prefix}{_rupiah(value)}" if value is not None else f"{prefix}-"


def _strip_pages(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _strip_pages(inner) for key, inner in value.items() if key != "_halaman"}
    if isinstance(value, list):
        return [_strip_pages(inner) for inner in value]
    return value


def _sbm_row(node: _Node) -> dict[str, Any]:
    currency = node.node.get("mata_uang") or ""
    return {"values": {"no": full_number(node.path), "uraian": " › ".join(label for label in node.labels if label),
                       "satuan": node.node.get("satuan") or "",
                       "besaran": format_amount(node.node["besaran"], f"{currency} " if currency else "")},
            "source_page": node.page}


def sbm_result(data: dict[str, Any], fiscal_year: int) -> Extracted:
    """Baris tampilan dan peringatan dari JSON ``sbm_extractor`` (dengan ``_halaman``)."""
    nodes = list(_sbm_nodes(data))
    leaves = [node for node in nodes if "besaran" in node.node]
    if not leaves:
        raise ExtractionError("Tidak ada tarif yang terbaca dari PDF ini. Pastikan berkasnya PMK/KMK Standar Biaya Masukan "
                              "yang memuat lampiran tarif.")
    by_where = {node.where: node for node in nodes}
    report = _module("sbm_extractor").audit(data)
    grouped: dict[tuple[str, str, str], list[tuple[str, int | None]]] = {}
    for category, where, label in report.get("kejanggalan", []):
        if category in _SBM_ISSUES:
            node = by_where.get(where)
            place = f"{full_number(node.path) if node else where} {label}".strip()
            grouped.setdefault(_SBM_ISSUES[category], []).append((place, node.page if node else None))
    numbering = [((_QUOTED.search(str(item.get("pesan"))) or [None, ""])[1], item.get("halaman"))
                 for item in report.get("peringatan", [])]
    if numbering:
        grouped[_NUMBERING] = numbering
    warnings = [_warning(*issue, places) for issue, places in grouped.items()]
    pdf_year = (data.get("dokumen") or {}).get("tahun_anggaran")
    if isinstance(pdf_year, int) and pdf_year != fiscal_year:
        warnings.insert(0, _warning("tahun_berbeda", "Tahun anggaran berbeda",
                                    f"PDF ini untuk TA {pdf_year}, sedangkan Anda mengisi TA {fiscal_year}. Pastikan "
                                    "tahunnya benar sebelum mengaktifkan.", []))
    return Extracted(data=_strip_pages(data), rows=[_sbm_row(node) for node in leaves], warnings=warnings)


def extract_sbm(pdf_path: Path, fiscal_year: int) -> Extracted:
    try:
        data = _module("sbm_extractor").extract(str(pdf_path), "I", True, True, False)
    except SystemExit as exc:
        raise ExtractionError(f"PDF SBM tidak dapat dibaca: {exc}") from None
    return sbm_result(data, fiscal_year)


# ---------------------------------------------------------------------------
# BAS
# ---------------------------------------------------------------------------

def _bas_row(row: dict[str, Any]) -> dict[str, Any]:
    return {"values": {"kode_akun": str(row.get("kode_akun", "")), "uraian": str(row.get("uraian_akun") or "")},
            "source_page": row.get("physical_page")}


def bas_result(doc: dict[str, Any], report: dict[str, Any], text: str) -> Extracted:
    """Baris tampilan, koreksi OCR, dan peringatan dari keluaran ``ekstrak_segmen_beban.extract``."""
    rows = [row for segment in doc.get("segments", []) for row in segment.get("rows", [])]
    if not any(len(str(row.get("kode_akun", ""))) == 6 for row in rows):
        raise ExtractionError("Tidak ada kode akun 6 digit yang terbaca. Pastikan berkasnya KEP Dirjen Perbendaharaan "
                              "tentang kodefikasi segmen akun yang memuat Penjelasan Uraian Segmen Akun Belanja.")
    fixes = bas_ocr.fix_rows(rows)
    line_pages = _module("ekstrak_segmen_beban").page_maps(text.split("\n"))[0]  # source_line → halaman PDF

    def page_of(item: dict[str, Any]) -> int | None:
        line = item.get("source_line")
        return line_pages[line - 1] if isinstance(line, int) and 0 < line <= len(line_pages) else None

    warnings = []
    if fixes:
        warnings.append(_warning(
            "koreksi_ocr", "Salah baca pindaian dikoreksi otomatis",
            "Uraian akun berikut dikoreksi otomatis dari salah baca pindaian (mis. \"Belania\" menjadi \"Belanja\"). "
            "Pastikan koreksinya benar.",
            [(f"{fix['kode_akun']}: {fix['sebelum']} → {fix['sesudah']}", fix["halaman"]) for fix in fixes]))
    empty = [(str(item.get("kode_akun")), page_of(item)) for item in report.get("empty_uraian", [])]
    empty += [(str(row.get("kode_akun")), row.get("physical_page")) for row in rows
              if "code_without_name" in (row.get("flags") or []) and str(row.get("kode_akun")) not in {code for code, _ in empty}]
    if empty:
        warnings.append(_warning("uraian_kosong", "Kode akun tanpa uraian",
                                 "RAB yang memakai kode ini akan diminta diperiksa manual pada IV.B.", empty))
    duplicates = [(str(item.get("kode_akun")), page_of(item)) for item in report.get("duplicates", [])]
    if duplicates:
        warnings.append(_warning("kode_ganda", "Kode akun tercatat dua kali",
                                 "Uraian yang dipakai adalah yang pertama terbaca. Pastikan uraiannya sesuai PDF.", duplicates))
    missing = [(str(item.get("text") or "").strip()[:80], page_of(item)) for item in report.get("possible_missing_code", [])]
    missing += [(f"{item.get('kode_akun')} (tanpa induk)", page_of(item)) for item in report.get("orphans", [])]
    if missing:
        warnings.append(_warning("kode_terlewat", "Kemungkinan ada kode akun yang terlewat",
                                 "Ada baris yang tampak seperti kode akun tetapi tidak terbaca sebagai kode, atau kode yang "
                                 "induknya tidak ditemukan. Cocokkan dengan PDF.", missing))
    return Extracted(data=doc, rows=[_bas_row(row) for row in rows], warnings=warnings)


def extract_bas(pdf_path: Path) -> Extracted:
    module = _module("ekstrak_segmen_beban")
    try:
        text = module.pdf_to_text(pdf_path)
        doc, report = module.extract(text, BAS_SECTION, True)
    except SystemExit as exc:
        raise ExtractionError(f"PDF BAS tidak dapat dibaca: {exc}") from None
    return bas_result(doc, report, text)


def view_rows(table_type: str, data: dict[str, Any]) -> list[dict[str, Any]]:
    """Baris tampilan untuk JSON tanpa nomor halaman (tabel bawaan)."""
    if table_type == "bas":
        return [_bas_row(row) for segment in data.get("segments", []) for row in segment.get("rows", [])]
    return [_sbm_row(node) for node in _sbm_nodes(data) if "besaran" in node.node]
