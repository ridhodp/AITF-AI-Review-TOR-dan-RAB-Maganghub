#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
defect_tor.py - Generator "defect" untuk TOR/KAK (data uji bagi AI pereviu TOR).

Membuat TOR yang lengkap menjadi tidak lengkap berdasarkan Bagian I checklist
("APAKAH TOR SESUAI DENGAN FORMAT? (KELENGKAPAN)", butir I.A - I.T) pada
Checklist_Reviu_Analisis.xlsx, sheet "Screening satu".

Metode defect: HAPUS_UNSUR, HAPUS_UNSUR_PLACEHOLDER, SIMBOL_ANEH, TUKAR_ISI, ditambah dua
"common problem" dari biro perencanaan:
  HAPUS_JUDUL - judul bagian hilang, isinya tetap ada (Latar Belakang tanpa judul sehingga
                Dasar Hukum/Gambaran Umum sejajar; Strategi Pencapaian Keluaran tanpa judul
                sehingga langsung Metode Pelaksanaan; Tahapan/timeline tanpa sub-judul).
  TAHUN_LAMA  - tahun anggaran di Tahapan/Kurun Waktu/Biaya diganti tahun lama (TA-1 / TA-2).
Semua keterangan defect hanya ditulis pada file metadata (kunci jawaban);
teks TOR cacat tidak diberi tanda apa pun.

Contoh:
    python defect_tor.py --input_dir ./tor_asli --checklist ./Checklist_Reviu_Analisis.xlsx \
        --output_dir ./out --seed 42
    python defect_tor.py --input_dir ./tor_asli --checklist ./Checklist.xlsx --output_dir ./out --dry_run
    python defect_tor.py --selftest

Python 3.10+, hanya library standar + openpyxl.
"""
from __future__ import annotations

import argparse
import copy
import csv
import difflib
import hashlib
import json
import logging
import random
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

log = logging.getLogger("defect_tor")

# =============================================================================
# KONSTANTA & KONFIGURASI (semua bisa ditimpa lewat --config JSON)
# =============================================================================
MASK_RE = r"\[MASKED[^\]]*\]"
MASK_PAT = re.compile(MASK_RE)
FLAGS = re.IGNORECASE | re.MULTILINE

M_HAPUS = "HAPUS_UNSUR"
M_PLACEHOLDER = "HAPUS_UNSUR_PLACEHOLDER"
M_SIMBOL = "SIMBOL_ANEH"
M_TUKAR = "TUKAR_ISI"
M_JUDUL = "HAPUS_JUDUL"
M_TAHUN = "TAHUN_LAMA"
ALL_METHODS = [M_HAPUS, M_PLACEHOLDER, M_SIMBOL, M_TUKAR, M_JUDUL, M_TAHUN]

UNIT_ORDER = ["I.A", "I.B", "I.C", "I.D", "I.E", "I.F", "I.G", "I.H", "I.I", "I.J", "I.K", "I.L",
              "I.M.1", "I.M.2", "I.M.3", "I.N", "I.O.1", "I.O.2", "I.O.3", "I.P", "I.Q", "I.R",
              "I.S", "I.T"]

UNIT_NAMES = {
    "I.A": "Kementerian/Lembaga", "I.B": "Unit Eselon I/II", "I.C": "Program",
    "I.D": "Sasaran Program", "I.E": "Indikator Kinerja Program", "I.F": "Kegiatan",
    "I.G": "Sasaran Kegiatan", "I.H": "Indikator Kinerja Kegiatan",
    "I.I": "Klasifikasi Rincian Output", "I.J": "Rincian Output",
    "I.K": "Volume Rincian Output", "I.L": "Satuan Rincian Output",
    "I.M.1": "Latar Belakang", "I.M.2": "Dasar Hukum", "I.M.3": "Gambaran Umum",
    "I.N": "Penerima Manfaat", "I.O.1": "Strategi Pencapaian Keluaran",
    "I.O.2": "Metode Pelaksanaan", "I.O.3": "Tahapan dan Waktu Pelaksanaan",
    "I.P": "Kurun Waktu Pencapaian Keluaran", "I.Q": "Biaya yang Diperlukan",
    "I.R": "Manajemen Risiko", "I.S": "Penanggung Jawab dan Tanda Tangan", "I.T": "NIP",
}
UNIT_PARENT = {"I.M.2": "I.M.1", "I.M.3": "I.M.1", "I.O.2": "I.O.1", "I.O.3": "I.O.1"}
UNIT_CHILDREN = {"I.M.1": ["I.M.2", "I.M.3"], "I.O.1": ["I.O.2", "I.O.3"]}
SWAPPABLE = ["I.M.2", "I.M.3", "I.N", "I.O.2", "I.O.3", "I.P", "I.Q", "I.R"]
SECTION_UNITS = {"I.M.1": "latar", "I.M.2": "dasar", "I.M.3": "gambaran", "I.N": "penerima",
                 "I.O.1": "strategi", "I.O.2": "metode", "I.O.3": "tahapan", "I.P": "kurun",
                 "I.Q": "biaya", "I.R": "risiko"}
HEADER_UNITS = ["I.A", "I.B", "I.C", "I.D", "I.E", "I.F", "I.G", "I.H", "I.I", "I.J", "I.K", "I.L"]

# Label header (baris "Label: nilai" ATAU baris tabel "| Label | : | nilai |")
HEADER_LABELS: dict[str, list[str]] = {
    "I.A": [r"Kementerian\s*Negara\s*/\s*Lembaga", r"Kementerian\s*/\s*Lembaga", r"K\s*/\s*L"],
    "I.B": [r"Unit\s+Eselon\s+I\s*/\s*II", r"Unit\s+Eselon\s+II", r"Unit\s+Eselon\s+I"],
    "I.C": [r"Program"],
    "I.D": [r"Sasaran\s+Program"],
    "I.E": [r"Indikator\s+Kinerja\s+Program"],
    "I.F": [r"Kegiatan"],
    "I.G": [r"Sasaran\s+Kegiatan"],
    "I.H": [r"Indikator\s+Kinerja\s+Kegiatan"],
    "I.I": [r"Klasifikasi\s+Rincian\s+Output"],
    "I.J": [r"Rincian\s+Output"],
    "I.K": [r"Volume\s+Rincian\s+Output", r"Volume\s+RO", r"Volume(?:\s+(?:Keluaran|Output))?(?:\s*/\s*Target)?"],
    "I.L": [r"Satuan\s+Rincian\s+Output", r"Satuan\s+RO", r"Satuan\s+Ukur(?:an)?(?:\s+Keluaran)?", r"Satuan"],
}
# label header lain yang bukan unit target tetapi menjadi pembatas
HEADER_EXTRA_LABELS = [
    r"Indikator\s+(?:Klasifikasi\s+Rincian\s+Output|KRO|IKRO)",
    r"Indikator\s+(?:Rincian\s+Output|RO|IRO)",
    r"Prioritas\s+Program",
]

# Heading bab (dicocokkan pada teks heading setelah penomoran dibuang; anchor awal)
HEADING_PATTERNS: dict[str, list[str]] = {
    "latar": [r"Latar\s*Belakang"],
    "dasar": [r"Dasar\s*Hukum"],
    "gambaran": [r"Gambaran\s*Umum"],
    "penerima": [r"(?:Manfaat\s+Program\s+dan\s+)?Penerima\s*Manfaat"],
    "ruang": [r"Ruang\s*Lingkup"],
    "strategi": [r"Strategi\s+Pencapaian(?:\s+Keluaran)?"],
    "metode": [r"Metode\s+(?:Pelaksanaan|Pengadaan)"],
    "tahapan": [r"Tahapan\s+(?:dan\s+)?Waktu\s+Pelaksanaan", r"Tahapan\s+Pelaksanaan", r"Tahapan\s+Kegiatan", r"Waktu\s+Pelaksanaan"],
    "kurun": [r"Kurun\s+Waktu", r"Tahapan\s+dan\s+Kurun\s+Waktu", r"Timeline\b"],
    "cba": [r"Cost\s*(?:and|&|dan|-)?\s*Benefit", r"Analis(?:is|a)?\s+Biaya\s+(?:(?:dan|&)\s+)?Manfaat"],
    "biaya": [r"Biaya\s+(?:yang\s+)?(?:Diperlukan|Dikeluarkan|Dibutuhkan)",
              r"Biaya\s+dan\s+Sumber\s+Anggaran",
              r"Rencana\s+Anggaran\s+Biaya", r"Kebutuhan\s+(?:Biaya|Anggaran)",
              r"Biaya\s+(?:dan|&)\s+Manfaat"],
    "risiko": [r"Manajemen\s+Risiko", r"Risk\s+Management"],
    "kpi": [r"Key\s+Performance\s+Indikat\w*", r"KPI\b"],
    "rincian_anggaran": [r"Rincian\s+Anggaran(?:\s+Biaya)?"],
    "pengesahan": [r"Pengesahan(?:\s+Penanggung\s+Jawab)?(?:\s+Kegiatan)?", r"Penanggung\s+Jawab\s+Kegiatan"],
}
FUZZY_PHRASES = {
    "latar": "Latar Belakang", "dasar": "Dasar Hukum", "gambaran": "Gambaran Umum",
    "penerima": "Penerima Manfaat", "ruang": "Ruang Lingkup",
    "strategi": "Strategi Pencapaian Keluaran", "metode": "Metode Pelaksanaan",
    "tahapan": "Tahapan dan Waktu Pelaksanaan", "kurun": "Kurun Waktu Pencapaian Keluaran",
    "biaya": "Biaya yang Diperlukan", "risiko": "Manajemen Risiko",
    "kpi": "Key Performance Indicator", "cba": "Cost Benefit Analysis",
    "rincian_anggaran": "Rincian Anggaran",
}
LEAF_CANON = {"dasar", "gambaran", "metode", "tahapan"}
CHILDREN = {"latar": {"dasar", "gambaran"}, "strategi": {"metode", "tahapan"}}

KOTA_TANGGAL = (r"^[ \t]*[A-Z][A-Za-z.\- ]{2,30},[ \t]*(?:\d{1,2}[ \t]+)?"
                r"(?:Januari|Februari|Maret|April|Mei|Juni|Juli|Agustus|Agu|September|Sept?|"
                r"Oktober|Okt|November|Nov|Desember|Des)[a-z]*\.?[ \t]+\d{4}")
NIP_LINE = (r"(?P<lab>^[ \t]*(?:\|[ \t]*)?(?:NIP\.?(?:[ \t]*\|)?[ \t]*:?"
            r"|(?:[^|\n]*\|[ \t]*)?(?=\[MASKED[^\]\n]*NIP)))[ \t]*"
            r"(?P<val>\d{8,}|" + MASK_RE + r")")
ANNOT_RE = r"\[Tanda\s*tangan\s*:[^\]]*\]"
ANNOT_FIELDS = {
    "ttd": r"(Tanda\s*tangan\s*:\s*)(?:ada|tidak ada|tidak valid)(?:\s*\([^)]*\))?",
    "pj": r"(Penanggung\s*jawab\s*:\s*)(?:ada|tidak ada|tidak valid)",
    "nip": r"(NIP\s*:\s*)(?:ada|tidak ada|tidak valid)",
}

PLACEHOLDERS = ["[diisi kemudian]", "............", "TBD", "-", "[ISI DI SINI]", "xxx"]
SYMBOLS = ["@#$%^&*()_+", "Ω≈ç√∫˜µ≤≥", "�����", "xq9#zT!!k@@", "~~~ ??? ///",
           "¤§¶†‡•‰", "<<>> ;;; ::", "£¢∞§¶•ªº", "!!@@##$$%%^^", "ж§ΩЖ¿¡※‡"]

DEFAULT_CFG: dict[str, Any] = {
    "header_labels": HEADER_LABELS,
    "header_extra_labels": HEADER_EXTRA_LABELS,
    "heading_patterns": HEADING_PATTERNS,
    "placeholders": PLACEHOLDERS,
    "symbols": SYMBOLS,
    "kota_tanggal": KOTA_TANGGAL,
    "nip_line": NIP_LINE,
    "annot_re": ANNOT_RE,
    "biaya_fallback_cba": True,        # I.Q boleh dipenuhi bab Analisis Biaya Manfaat bila bab Biaya tidak ada
    "biaya_include_cba_after": True,   # I.Q ikut mencakup bagian Cost Benefit Analysis yang langsung menyusul
    "fuzzy_ratio": 0.85,
    # common problem
    "judul_units": ["I.M.1", "I.O.1", "I.O.3"],     # HAPUS_JUDUL boleh dikenakan ke butir ini
    # TAHUN_LAMA hanya untuk jadwal/kurun waktu/biaya. Gambaran Umum (I.M.3) sengaja tidak: di TOR asli
    # tahun lama di sana hampir selalu rujukan data/konteks yang sah (RPJMN 2025-2029, data BPS 2024, dst.).
    "tahun_units": ["I.O.3", "I.P", "I.Q"],
    "tahun_mundur": [1, 2],                          # tahun lama = TA - salah satu nilai ini
    "common_feedback": {
        M_JUDUL: "Tambahkan judul bagian {unsur} secara eksplisit sesuai format TOR; isi bagian "
                 "tersebut sudah ada tetapi tidak diberi judul/sub-judul tersendiri.",
        M_TAHUN: "Sesuaikan tahun pada bagian {unsur} dengan tahun anggaran TOR (TA {ta}); "
                 "dokumen masih memakai tahun {old}.",
    },
}

SEP = r"[ \t]*(?:\|[ \t]*:[ \t]*\||\||:)"
NUM_PREFIX = re.compile(r"^(?:\(?(?:[A-Za-z]|[IVXLC]{1,5}|\d{1,2}(?:\.\d{1,2})*)[.)]\s*)+")
TABLE_LINE = re.compile(r"^\s*\|")
SEP_ROW = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")
BULLET_LINE = re.compile(r"^[ \t]*(?:\d{1,2}[.)]|[-•●▪*]|[a-zA-Z][.)])[ \t]+\S")
EMPTY_VALUE = re.compile(r"^(?:[\W_]*|tbd|xxx|n/?a|tidak ada|belum ada|nihil|"
                         r"\[?\s*(?:diisi|isi)[^\]]*\]?)$", re.IGNORECASE)
SENT = "\ue000"


class DefectVerificationError(Exception):
    """Verifikasi otomatis gagal untuk satu file."""


# =============================================================================
# DATACLASS
# =============================================================================
@dataclass
class Unit:
    id: str
    nama: str
    start: int
    end: int
    label_end: int
    parent: Optional[str] = None
    is_table: bool = False
    kind: str = "section"                 # header | section | sign | nip
    aux: dict = field(default_factory=dict)


@dataclass
class Edit:
    start: int
    end: int
    new: str
    role: str = "main"                    # main | annot
    unit_id: str = ""
    item: int = 0
    ns: int = 0                           # offset awal pada teks cacat
    ne: int = 0
    info: dict = field(default_factory=dict)


@dataclass
class Heading:
    start: int
    end: int
    level: int
    text: str
    canon: Optional[str]
    rank: int = 0
    numbered: bool = False
    md: bool = True
    soft: bool = False
    toc: bool = False


@dataclass
class Analysis:
    headings: list
    closing: Optional[int]
    header_end: int


@dataclass
class Defect:
    defect_id: str = ""
    checklist_id: str = ""
    unsur: str = ""
    metode: str = ""
    lokasi_section: str = ""
    original_text: str = ""
    defected_text: str = ""
    offset_asli: dict = field(default_factory=dict)
    offset_defect: dict = field(default_factory=dict)
    swap_group_id: Optional[str] = None
    swapped_with: Optional[str] = None
    residual_mentions: list = field(default_factory=list)
    expected_result: str = "TIDAK TERPENUHI"
    expected_feedback: str = ""
    catatan: str = ""
    additional_edits: list = field(default_factory=list)
    # internal (tidak ditulis ke JSON)
    orig_full: str = ""
    def_full: str = ""
    edits: list = field(default_factory=list)

    def to_json(self) -> dict:
        d = {k: getattr(self, k) for k in (
            "defect_id", "checklist_id", "unsur", "metode", "lokasi_section", "original_text",
            "defected_text", "offset_asli", "offset_defect", "swap_group_id", "swapped_with",
            "residual_mentions", "expected_result", "expected_feedback", "catatan")}
        d["original_len"] = len(self.orig_full)
        d["defected_len"] = len(self.def_full)
        d["additional_edits"] = self.additional_edits
        return d


# =============================================================================
# UTILITAS UMUM
# =============================================================================
def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("\u00ad", "").replace("\u200b", "")).strip()


def _trunc(s: str, n: int = 300) -> str:
    return s if len(s) <= n else s[:n] + "..."


def load_config(path: Optional[str]) -> dict:
    """Muat konfigurasi default lalu timpa dengan file JSON (--config) bila ada."""
    cfg = copy.deepcopy(DEFAULT_CFG)
    if path:
        with open(path, encoding="utf-8") as f:
            user = json.load(f)
        for k, v in user.items():
            if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                cfg[k].update(v)
            else:
                cfg[k] = v
    return cfg


def rstrip_pos(text: str, end: int, floor: int = 0) -> int:
    while end > floor and text[end - 1].isspace():
        end -= 1
    return end


def line_start(text: str, pos: int) -> int:
    return text.rfind("\n", 0, pos) + 1


def line_end(text: str, pos: int) -> int:
    e = text.find("\n", pos)
    return len(text) if e < 0 else e


def has_table(s: str) -> bool:
    return any(TABLE_LINE.match(l) for l in s.split("\n"))


# =============================================================================
# CHECKLIST
# =============================================================================
class _XlsCell:
    def __init__(self, value):
        self.value = value


class _XlsSheet:
    def __init__(self, sh):
        self._sh = sh

    def iter_rows(self):
        for i in range(self._sh.nrows):
            yield [_XlsCell(v if v != "" else None) for v in self._sh.row_values(i)]


class _XlsBook:
    """Adaptor tipis xlrd -> antarmuka openpyxl yang dipakai load_checklist (sheetnames, [], iter_rows)."""
    def __init__(self, path: str):
        try:
            import xlrd
        except ImportError:
            raise SystemExit("File .xls butuh paket xlrd:  pip install xlrd   "
                             "(atau buka di Excel lalu Save As .xlsx).") from None
        self._wb = xlrd.open_workbook(path)
        self.sheetnames = self._wb.sheet_names()

    def __getitem__(self, name: str) -> _XlsSheet:
        return _XlsSheet(self._wb.sheet_by_name(name))


def _open_workbook(path: str):
    """Buka .xlsx/.xlsm lewat openpyxl; .xls (format lama) lewat xlrd."""
    if str(path).lower().endswith(".xls"):
        return _XlsBook(path)
    import openpyxl
    return openpyxl.load_workbook(path, data_only=True)


def load_checklist(path: str) -> dict[str, dict]:
    """Baca Bagian I sheet 'Screening satu'. Return {id_unit: {unsur, feedback, pertanyaan}}."""
    wb = _open_workbook(path)
    ws = None
    for name in wb.sheetnames:
        if name.strip().lower() == "screening satu":
            ws = wb[name]
    if ws is None:
        log.warning("Sheet 'Screening satu' tidak ditemukan; memakai sheet pertama.")
        ws = wb[wb.sheetnames[0]]
    rows = [[("" if c.value is None else str(c.value).strip()) for c in r] for r in ws.iter_rows()]
    r0 = r1 = None
    for i, r in enumerate(rows):
        joined = " ".join(r).upper()
        if r0 is None and "APAKAH TOR SESUAI DENGAN FORMAT" in joined:
            r0 = i
        elif r0 is not None and "APAKAH PROGRAM BERKUALITAS" in joined:
            r1 = i
            break
    if r0 is None:
        log.warning("Bagian I checklist tidak ditemukan; feedback akan kosong.")
        return {}
    r1 = r1 if r1 is not None else len(rows)
    hdr = None
    cid = ccrit = cfb = None
    for i in range(r0, r1):
        up = [c.upper() for c in rows[i]]
        if any(c == "CHECKLIST" for c in up):
            hdr = i
            cid = up.index("CHECKLIST")
            ccrit = next((j for j, c in enumerate(up) if "KRITERIA" in c), None)
            cfb = next((j for j, c in enumerate(up) if "CONTOH FEEDBACK" in c), None)
            break
    if hdr is None or ccrit is None or cfb is None:
        log.warning("Header kolom checklist tidak lengkap; feedback akan kosong.")
        return {}
    cq = cid + 1 if cid + 1 < ccrit else cid
    leaves: dict[str, dict] = {}
    mains: dict[str, dict] = {}
    cur_q = ""
    for i in range(hdr + 1, r1):
        r = rows[i]
        get = lambda j: r[j] if j is not None and j < len(r) else ""
        idv, q, crit, fb = get(cid), get(cq), get(ccrit), get(cfb)
        if re.fullmatch(r"I\.[A-Z]", idv.upper()):
            cur_q = q
            mains[idv.upper()] = {"pertanyaan": q, "feedback": fb}
        if re.fullmatch(r"I\.[A-Z]\.\d+", crit.upper()):
            leaves[crit.upper()] = {"pertanyaan": q or cur_q, "feedback": fb}

    def unsur_of(q: str, fallback: str) -> str:
        m = re.search(r"informasi\s+(.+?)\s*\??\s*$", q, re.IGNORECASE)
        return m.group(1).strip() if m else (q.rstrip("? ") or fallback)

    items: dict[str, dict] = {}
    for uid in UNIT_ORDER:
        base = ".".join(uid.split(".")[:2])
        cand = leaves.get(uid) or leaves.get(uid + ".1")
        fb = cand["feedback"] if cand else ""
        q = cand["pertanyaan"] if cand else ""
        if not fb:
            par = UNIT_PARENT.get(uid)
            alt = leaves.get(par) if par else None
            alt = alt or mains.get(base) or mains.get(uid)
            if alt:
                fb = alt["feedback"]
                q = q or alt["pertanyaan"]
        if not cand and not fb and not q:
            log.warning("Butir %s tidak ditemukan di checklist.", uid)
        items[uid] = {"unsur": unsur_of(q, UNIT_NAMES[uid]) if q else UNIT_NAMES[uid],
                      "feedback": fb, "pertanyaan": q}
    return items


# =============================================================================
# TOR I/O
# =============================================================================
def load_tor(path: Path) -> tuple[Any, str, str]:
    """Return (data_json, key, text). Auto-detect: key 'context', atau string terpanjang."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError(f"Struktur JSON tidak dikenali (bukan objek): {type(data).__name__}")
    if isinstance(data.get("context"), str):
        return data, "context", data["context"]
    strs = {k: v for k, v in data.items() if isinstance(v, str)}
    if not strs:
        raise ValueError("Tidak ada value string pada objek JSON tingkat atas.")
    key = max(strs, key=lambda k: len(strs[k]))
    if len(strs[key]) < 500:
        raise ValueError(
            f"Skema JSON tidak dikenali: tidak ada key 'context' dan string terpanjang "
            f"('{key}') hanya {len(strs[key])} karakter. Key tingkat atas: {list(data)[:8]}")
    return data, key, strs[key]


# =============================================================================
# LOCATOR
# =============================================================================
def parse_headings(text: str, cfg: dict) -> list[Heading]:
    pats = {k: [re.compile(p, FLAGS) for p in v] for k, v in cfg["heading_patterns"].items()}
    fz = cfg.get("fuzzy_ratio", 0.85)
    heads: list[Heading] = []
    pos = 0
    for line in text.split("\n"):
        ls, le = pos, pos + len(line)
        pos = le + 1
        s = line.strip()
        if not s:
            continue
        mdm = re.match(r"^(#{1,6})[ \t]*(.*)$", s)
        if mdm:
            md, level, raw = True, len(mdm.group(1)), mdm.group(2)
        else:
            if s.startswith("|") or len(s) > 90:
                continue
            md, level, raw = False, 0, s
        raw_n = _norm(raw)
        if not raw_n:
            continue
        nm = NUM_PREFIX.match(raw_n)
        numbered = bool(nm)
        core = (raw_n[nm.end():] if nm else raw_n).rstrip(" :")
        canon, rank = None, 0
        for key, plist in pats.items():
            for r, p in enumerate(plist):
                m = p.match(core)
                if m and (md or (len(core) - m.end() <= 40 and not core.endswith("."))):
                    canon, rank = key, r
                    break
            if canon:
                break
        if not canon and (md or (numbered and len(core) <= 50)) and len(core) <= 80:
            best, best_r = None, fz
            for key, phrase in FUZZY_PHRASES.items():
                if key not in pats:
                    continue
                ratio = difflib.SequenceMatcher(None, core[:len(phrase) + 2].lower(), phrase.lower()).ratio()
                if ratio >= best_r:
                    best, best_r = key, ratio
            if best:
                canon, rank = best, 5
        toc = bool(canon and re.search(r"(?:[.\u2026]{2,}\s*|\s+)\d{1,3}\s*$", core))
        soft = bool(md and not numbered and not canon and re.fullmatch(r"(?:\s*" + MASK_RE + r"\s*)+", raw_n))
        if md and not numbered and not canon and not soft:
            continue                       # heading tak bernomor & tak dikenal: bukan batas struktural
        if not md and not canon:
            continue
        if not md:
            level = 4 if canon in LEAF_CANON else 3
        heads.append(Heading(ls, le, level, raw_n, canon, rank, numbered, md, soft, toc))
    # pilih satu heading primer per canon; sisanya didemosi
    by: dict[str, list[Heading]] = {}
    for h in heads:
        if h.canon:
            by.setdefault(h.canon, []).append(h)
    drop = set()
    for k, lst in by.items():
        best = min(lst, key=lambda h: (h.toc, h.rank, 0 if h.md else 1, h.level, h.start))
        for h in lst:
            if h is not best:
                h.canon = None
                if not h.md or not h.numbered:
                    drop.add(id(h))
    return [h for h in heads if id(h) not in drop]


def find_closing(text: str, cfg: dict, heads: list[Heading]):
    """Return (closing_start | None, nip_match | None)."""
    kt = re.compile(cfg["kota_tanggal"], FLAGS)
    ms = list(kt.finditer(text))
    closing = ms[-1].start() if ms else None
    if closing is None:
        for h in heads:
            if h.canon == "pengesahan":
                closing = h.start
    nip_re = re.compile(cfg["nip_line"], FLAGS)
    nm = None
    for m in nip_re.finditer(text, closing or 0):
        nm = m
    if closing is None and nm is None:
        last_head = max([h.start for h in heads if h.canon], default=0)
        for am in re.finditer(cfg["annot_re"], text, FLAGS):
            if am.start() > last_head:
                closing = line_start(text, am.start())
                break
    if closing is None and nm is not None:
        ann = list(re.finditer(cfg["annot_re"], text[max(0, nm.start() - 800):nm.start()], FLAGS))
        if ann:
            closing = line_start(text, max(0, nm.start() - 800) + ann[-1].start())
    return closing, nm


def _boundary(text, heads, h, closing):
    excl = CHILDREN.get(h.canon, set())
    for g in heads:
        if g.start <= h.start:
            continue
        if g.soft:
            return g.start, g
        if g.canon and g.canon not in excl:
            return g.start, g
        if (g.numbered or g.canon) and g.level <= h.level:
            return g.start, g
    return len(text), None


def locate_units(text: str, cfg: dict, name: str = "") -> tuple[dict, Analysis]:
    """Cari rentang semua unit I.A..I.T. Unit tak ditemukan => None (+ WARNING)."""
    heads = parse_headings(text, cfg)
    sel = {h.canon: h for h in heads if h.canon}
    closing, nipm = find_closing(text, cfg, heads)
    if "latar" in sel:
        hdr_end = sel["latar"].start
    else:
        cs = [h.start for h in heads if h.canon]
        hdr_end = min(cs) if cs else (closing if closing is not None else len(text))
    an = Analysis(heads, closing, hdr_end)
    units: dict[str, Optional[Unit]] = {u: None for u in UNIT_ORDER}

    # ---- header (I.A - I.L)
    def lab(rx):
        return re.compile(r"^[ \t]*(?:\|[ \t]*)?(?:%s)(?:[ \t]*\([^)\n]*\))?%s" % (rx, SEP), FLAGS)
    all_labels = [lab(rx) for v in cfg["header_labels"].values() for rx in v] + \
                 [lab(rx) for rx in cfg["header_extra_labels"]]

    def is_label_line(ln: str) -> bool:
        return any(p.match(ln) for p in all_labels)

    region = text[:hdr_end]
    for uid in HEADER_UNITS:
        ms = []
        for rx in cfg["header_labels"].get(uid, []):
            ms += list(lab(rx).finditer(region))
        if not ms:
            continue
        ms.sort(key=lambda m: m.start())
        m = ms[0]
        end = line_end(text, m.end())
        row = text[m.start():end].lstrip().startswith("|")
        if uid == "I.B":                                   # gabung baris "Unit Eselon" yang berurutan
            for m2 in ms[1:]:
                gap = text[end:m2.start()]
                if m2.start() > end and gap.strip() == "":
                    end = line_end(text, m2.end())
        elif not row:                                       # lanjutan baris bernomor/bullet
            pos = end + 1
            while pos < hdr_end:
                le = line_end(text, pos)
                ln = text[pos:le]
                if ln.strip() == "":
                    pos = le + 1
                    continue
                if BULLET_LINE.match(ln) and not is_label_line(ln):
                    end = le
                    pos = le + 1
                else:
                    break
        u = Unit(uid, UNIT_NAMES[uid], m.start(), end, m.end(), UNIT_PARENT.get(uid),
                 kind="header", aux={"row": row})
        u.is_table = row
        units[uid] = u

    # ---- bagian bab
    for uid, canon in SECTION_UNITS.items():
        h = sel.get(canon)
        if not h and canon == "biaya" and cfg.get("biaya_fallback_cba", True):
            h = sel.get("cba")          # longgar: "Analisis Biaya Manfaat" dianggap memenuhi I.Q
        if not h:
            continue
        b, g = _boundary(text, heads, h, closing)
        if closing is not None and closing > h.start:
            b = min(b, closing)
        if (canon == "biaya" and cfg.get("biaya_include_cba_after") and g is not None
                and g.canon == "cba" and g.start == b):
            b2, _ = _boundary(text, heads, g, closing)
            if closing is not None and closing > g.start:
                b2 = min(b2, closing)
            b = b2
        end = rstrip_pos(text, b, h.end)
        u = Unit(uid, UNIT_NAMES[uid], h.start, end, h.end, UNIT_PARENT.get(uid), kind="section")
        u.is_table = has_table(text[u.label_end:u.end])
        units[uid] = u

    # ---- Manajemen Risiko tanpa heading: cari lewat tabel risiko
    if units["I.R"] is None:
        ru = _locate_risk_by_table(text, hdr_end, closing)
        if ru:
            units["I.R"] = ru
            for uid, u in units.items():       # potong unit lain yang mengandung tabel risiko
                if u and uid != "I.R" and u.start < ru.start < u.end:
                    u.end = rstrip_pos(text, ru.start, u.label_end)
                    u.is_table = has_table(text[u.label_end:u.end])

    # ---- konsistensi induk-anak
    for cid, pid in UNIT_PARENT.items():
        c, p = units.get(cid), units.get(pid)
        if c and p and c.start < p.end < c.end:
            c.end = p.end
        if c and p and not (p.start <= c.start and c.end <= p.end):
            log.warning("[%s] %s tidak berada di dalam induk %s (urutan bab tidak lazim).", name, cid, pid)

    # ---- blok penutup I.S / I.T
    if closing is not None:
        s = closing
        e = nipm.start() if nipm else len(text)
        e = line_start(text, e) if nipm else e
        jm = re.search(r"^\s*(?:Powered\b|Page\s+\d)", text[s:e], FLAGS)
        if jm:
            e = s + jm.start()
        e = rstrip_pos(text, e, s)
        blk_end = line_end(text, nipm.end()) if nipm else e
        am = re.search(cfg["annot_re"], text[s:blk_end], FLAGS)
        annot = (s + am.start(), s + am.end()) if am else None
        first_line = text[s:line_end(text, s)]
        head_form = any(h.canon == "pengesahan" and h.start == s for h in heads)
        lab_end = line_end(text, s) if head_form else s
        if e > s:
            su = Unit("I.S", UNIT_NAMES["I.S"], s, e, lab_end, None, kind="sign",
                      aux={"annot": annot, "head_form": head_form})
            su.is_table = has_table(text[su.label_end:su.end])
            units["I.S"] = su
        del first_line
    if nipm is not None:
        ns = line_start(text, nipm.start())
        ne = line_end(text, nipm.end())
        annot = None
        scan_from = closing if closing is not None else max(0, ns - 800)
        am = re.search(cfg["annot_re"], text[scan_from:ne], FLAGS)
        if am:
            annot = (scan_from + am.start(), scan_from + am.end())
        row = text[ns:ne].lstrip().startswith("|")
        tu = Unit("I.T", UNIT_NAMES["I.T"], ns, ne, nipm.end("lab"), None, kind="nip",
                  aux={"annot": annot, "row": row})
        tu.is_table = row
        units["I.T"] = tu

    for uid in UNIT_ORDER:
        if units[uid] is None:
            log.warning("[%s] unit %s (%s) tidak ditemukan oleh locator.", name, uid, UNIT_NAMES[uid])
    return units, an


def _locate_risk_by_table(text: str, hdr_end: int, closing: Optional[int]) -> Optional[Unit]:
    lines = text.split("\n")
    offs, pos = [], 0
    for l in lines:
        offs.append(pos)
        pos += len(l) + 1
    i, found = 0, []
    while i < len(lines):
        if TABLE_LINE.match(lines[i]) and offs[i] >= hdr_end:
            j = i
            while j + 1 < len(lines) and TABLE_LINE.match(lines[j + 1]):
                j += 1
            h = lines[i].lower()
            if "identifikasi risiko" in h or ("risiko" in h and ("mitigasi" in h or "penyebab" in h)):
                found.append((i, j))
            i = j + 1
        else:
            i += 1
    if not found:
        return None
    i0, j0 = found[0]
    jlast = j0
    for (a, b) in found[1:]:
        if a - jlast <= 6:
            jlast = b
    start_line = i0
    k, seen = i0 - 1, 0
    while k >= 0 and seen < 4:
        if lines[k].strip() == "":
            k -= 1
            continue
        if TABLE_LINE.match(lines[k]) or lines[k].lstrip().startswith("#"):
            break
        if "risiko" in lines[k].lower():
            start_line = k
            if "antara lain" in lines[k].lower():
                break
        seen += 1
        k -= 1
    s = offs[start_line]
    e = offs[jlast] + len(lines[jlast])
    if closing is not None and e > closing:
        e = rstrip_pos(text, closing, s)
    u = Unit("I.R", UNIT_NAMES["I.R"], s, e, s, None, kind="section", aux={"fallback": True})
    u.is_table = True
    return u


def section_of(an: Analysis, pos: int) -> str:
    """Nama section (A > 1) untuk posisi karakter tertentu."""
    if an.closing is not None and pos >= an.closing:
        return "Penutup (Penanggung Jawab/Tanda Tangan)"
    if pos < an.header_end:
        return "Header"
    stack: list[Heading] = []
    for h in an.headings:
        if h.start > pos:
            break
        if h.soft:
            continue
        while stack and stack[-1].level >= h.level:
            stack.pop()
        stack.append(h)
    return " > ".join(_trunc(h.text, 60) for h in stack) if stack else "Header"


# =============================================================================
# BASELINE: GAP YANG SUDAH ADA
# =============================================================================
def _body_is_empty(body: str) -> bool:
    lines = body.split("\n")
    prose = []
    cells = []
    for i, l in enumerate(lines):
        if TABLE_LINE.match(l):
            first = i == 0 or not TABLE_LINE.match(lines[i - 1])
            if first or SEP_ROW.match(l):
                continue
            cells += [c.strip() for c in l.strip().strip("|").split("|")]
        else:
            prose.append(l)
    txt = re.sub(r"<br\s*/?>", " ", " ".join(prose + cells))
    txt = re.sub(r"\s+", " ", txt).strip()
    return bool(EMPTY_VALUE.match(txt))


def _annot_value(text: str, span, field_key: str) -> Optional[str]:
    if not span:
        return None
    m = re.search(ANNOT_FIELDS[field_key], text[span[0]:span[1]], FLAGS)
    if not m:
        return None
    v = re.search(r"(ada|tidak ada|tidak valid)", m.group(0)[len(m.group(1)):], re.IGNORECASE)
    return v.group(1).lower() if v else None


def detect_preexisting_gaps(text: str, units: dict) -> dict[str, str]:
    """Unit yang sudah tidak ada/kosong/'tidak ada' pada dokumen asli -> {id: keterangan}."""
    gaps: dict[str, str] = {}
    for uid in UNIT_ORDER:
        u = units.get(uid)
        if u is None:
            gaps[uid] = "Unsur tidak ditemukan pada dokumen asli (locator tidak menemukan label/heading)."
            continue
        body = text[u.label_end:u.end]
        if _body_is_empty(body):
            gaps[uid] = "Unsur ada tetapi isinya kosong/placeholder pada dokumen asli."
        elif u.kind == "sign":
            if _annot_value(text, u.aux.get("annot"), "pj") == "tidak ada":
                gaps[uid] = "Anotasi tanda tangan menyatakan penanggung jawab 'tidak ada' pada dokumen asli."
        elif u.kind == "nip":
            if _annot_value(text, u.aux.get("annot"), "nip") == "tidak ada":
                gaps[uid] = "Anotasi menyatakan NIP 'tidak ada' pada dokumen asli."
    return gaps


# =============================================================================
# TRANSFORMASI ISI
# =============================================================================
def gen_symbols(rng: random.Random, n: int, pool: list[str]) -> str:
    n = max(6, min(n, 200))
    s = ""
    while len(s) < n:
        s += rng.choice(pool) + (" " if rng.random() < 0.3 else "")
    return s[:n].rstrip() or pool[0]


def _fill_row(line: str, mode: str, rng, cfg) -> str:
    i = line.index("|")
    lead_ws, rest = line[:i], line[i:]
    core = rest.rstrip()
    trail = rest[len(core):]
    parts = core.split("|")
    out = []
    for k, p in enumerate(parts):
        if k == 0 or (k == len(parts) - 1 and p == ""):
            out.append(p)
        elif mode == M_PLACEHOLDER:
            out.append("  ")
        else:
            out.append(" " + gen_symbols(rng, min(max(len(p.strip()), 3), 24), cfg["symbols"]) + " "
                       if p.strip() else p)
    return lead_ws + "|".join(out) + trail


def _fill_row_body(body: str, mode: str, rng, cfg) -> str:
    """Isi sebuah baris tabel yang diawali label (mis. '| Program | : | nilai |')."""
    parts = body.split("|")
    first = True
    for k, p in enumerate(parts):
        if not p.strip():
            continue
        if mode == M_PLACEHOLDER:
            if first:
                parts[k] = " " + rng.choice(cfg["placeholders"]) + " "
                first = False
            else:
                parts[k] = "  "
        else:
            parts[k] = " " + gen_symbols(rng, min(max(len(p.strip()), 3), 24), cfg["symbols"]) + " "
    return "|".join(parts)


def transform_body(body: str, mode: str, rng, cfg, row: bool = False) -> str:
    """Ganti isi (setelah label) dengan placeholder/simbol; tabel: header dipertahankan, sel dikosongkan/disimbol."""
    m = re.match(r"\s*", body)
    lead = m.group(0)
    content = body[len(lead):]
    if row:
        return lead + _fill_row_body(content, mode, rng, cfg)
    lines = content.split("\n")
    prose_len = sum(len(l.strip()) for l in lines if l.strip() and not TABLE_LINE.match(l))
    out, placed = [], False
    for i, l in enumerate(lines):
        if TABLE_LINE.match(l):
            first = i == 0 or not TABLE_LINE.match(lines[i - 1])
            keep = (first and not MASK_PAT.search(l)) or SEP_ROW.match(l)   # baris ber-mask = isi, bukan header
            out.append(l if keep else _fill_row(l, mode, rng, cfg))
        elif l.strip() == "":
            out.append("")
        elif not placed:
            out.append("\x00PROSE\x00")
            placed = True
    # rapikan baris kosong berurutan
    clean: list[str] = []
    for l in out:
        if l == "" and (not clean or clean[-1] == ""):
            continue
        clean.append(l)
    while clean and clean[-1] == "":
        clean.pop()
    res = "\n".join(clean)
    if "\x00PROSE\x00" in res:
        rep = rng.choice(cfg["placeholders"]) if mode == M_PLACEHOLDER else gen_symbols(rng, prose_len, cfg["symbols"])
        res = res.replace("\x00PROSE\x00", rep)
    if not res.strip():                       # isi benar-benar kosong -> tetap beri jejak minimal agar berubah
        res = rng.choice(cfg["placeholders"]) if mode == M_PLACEHOLDER else gen_symbols(rng, 12, cfg["symbols"])
    return lead + res


def _annot_new(text: str, span, fields: list[str], valid_word: str) -> str:
    s = text[span[0]:span[1]]
    for f in fields:
        s = re.sub(ANNOT_FIELDS[f], lambda m: m.group(1) + valid_word, s, flags=FLAGS)
    return s


def _annot_edit(text, unit: Unit, fields, word) -> Optional[Edit]:
    a = unit.aux.get("annot")
    if not a:
        return None
    new = _annot_new(text, a, fields, word)
    if new == text[a[0]:a[1]]:
        return None
    return Edit(a[0], a[1], new, role="annot", unit_id=unit.id)


def _sign_fields(unit: Unit) -> list[str]:
    return ["ttd", "pj"] if unit.kind == "sign" else ["nip"]


# ---- empat metode defect -----------------------------------------------------
def apply_hapus(text: str, unit: Unit, rng=None, cfg=None) -> list[Edit]:
    """HAPUS_UNSUR: hapus label+isi tanpa jejak (rapikan newline saat perakitan)."""
    s, e = unit.start, unit.end
    if unit.kind == "sign":
        a = unit.aux.get("annot")
        if a and s <= a[0] and a[1] <= e:          # anotasi di dalam blok -> dipertahankan dg nilai 'tidak ada'
            return [Edit(s, e, _annot_new(text, a, ["ttd", "pj"], "tidak ada"), "main", unit.id)]
    if text[e:e + 1] == "\n":
        e += 1
    edits = [Edit(s, e, "", "main", unit.id)]
    if unit.kind in ("sign", "nip"):
        ae = _annot_edit(text, unit, _sign_fields(unit), "tidak ada")
        if ae and not (s <= ae.start < e):
            edits.append(ae)
    return edits


def _apply_fill(text: str, unit: Unit, mode: str, rng, cfg) -> list[Edit]:
    word = "tidak ada" if mode == M_PLACEHOLDER else "tidak valid"
    if unit.kind == "sign" and not unit.aux.get("head_form"):
        a = unit.aux.get("annot")
        inside = a and unit.start <= a[0] and a[1] <= unit.end
        if inside:
            pre = text[unit.start:a[0]]
            post = text[a[1]:unit.end]
            n = len(pre.strip()) + len(post.strip())
            fill = (rng.choice(cfg["placeholders"]) if mode == M_PLACEHOLDER
                    else gen_symbols(rng, n, cfg["symbols"]))
            new = fill + "\n" + _annot_new(text, a, ["ttd", "pj"], word)
            return [Edit(unit.start, unit.end, new, "main", unit.id)]
    body = text[unit.label_end:unit.end]
    row = bool(unit.aux.get("row"))
    new_body = transform_body(body, mode, rng, cfg, row=row)
    edits = [Edit(unit.label_end, unit.end, new_body, "main", unit.id)]
    if unit.kind in ("sign", "nip"):
        ae = _annot_edit(text, unit, _sign_fields(unit), word)
        if ae and not (unit.label_end <= ae.start < unit.end):
            edits.append(ae)
    return edits


def apply_placeholder(text: str, unit: Unit, rng, cfg) -> list[Edit]:
    """HAPUS_UNSUR_PLACEHOLDER: label tetap, isi diganti placeholder (sel tabel dikosongkan)."""
    return _apply_fill(text, unit, M_PLACEHOLDER, rng, cfg)


def apply_simbol(text: str, unit: Unit, rng, cfg) -> list[Edit]:
    """SIMBOL_ANEH: label tetap, isi diganti simbol acak (maks 200 karakter)."""
    return _apply_fill(text, unit, M_SIMBOL, rng, cfg)


def apply_tukar(text: str, a: Unit, b: Unit) -> list[Edit]:
    """TUKAR_ISI: tukar isi (setelah heading) antara dua unit leaf; heading tetap."""
    body_a = text[a.label_end:a.end]
    body_b = text[b.label_end:b.end]
    return [Edit(a.label_end, a.end, body_b, "main", a.id), Edit(b.label_end, b.end, body_a, "main", b.id)]


_MD_HEAD = re.compile(r"^([ \t]*)(#{1,6})")


def judul_applicable(text: str, unit: Unit, cfg: dict) -> bool:
    """HAPUS_JUDUL hanya untuk bab ber-heading yang isinya tidak kosong."""
    return (unit.id in cfg.get("judul_units", []) and unit.kind == "section"
            and not unit.aux.get("fallback") and unit.label_end > unit.start
            and bool(text[unit.label_end:unit.end].strip()))


def apply_judul(text: str, units: dict, unit: Unit) -> list[Edit]:
    """HAPUS_JUDUL: hapus baris judul saja; isi tetap. Sub-judul anak (markdown) dinaikkan
    ke level induk sehingga tampak sejajar (mis. Dasar Hukum & Gambaran Umum tanpa Latar Belakang)."""
    e = unit.label_end
    if text[e:e + 1] == "\n":
        e += 1
    edits = [Edit(unit.start, e, "", "main", unit.id)]
    pm = _MD_HEAD.match(text[unit.start:unit.label_end])
    if pm:
        plevel = len(pm.group(2))
        for cid in UNIT_CHILDREN.get(unit.id, []):
            c = units.get(cid)
            if not c or not (unit.start <= c.start < unit.end) or c.label_end <= c.start:
                continue
            line = text[c.start:c.label_end]
            cm = _MD_HEAD.match(line)
            if cm and len(cm.group(2)) > plevel:
                new = cm.group(1) + "#" * plevel + line[cm.end(2):]
                edits.append(Edit(c.start, c.label_end, new, "aux", unit.id,
                                  info={"keterangan": f"sub-judul {cid} dinaikkan sejajar"}))
    return edits


def detect_ta_year(text: str) -> Optional[int]:
    """Tahun anggaran TOR. Prioritas: penyebutan pertama 'TA 2027' / 'Tahun Anggaran 2027' / 'TAHUN 2027'
    di bagian judul (1.500 karakter pertama); lalu yang terbanyak di seluruh dokumen; lalu tahun 20xx terbanyak."""
    pat = r"(?:\bT\.?\s?A\.?|Tahun\s+Anggaran|\bTAHUN)\s*(20\d{2})\b"
    m = re.search(pat, text[:1500])
    if m:
        return int(m.group(1))
    c = Counter(int(m.group(1)) for m in re.finditer(pat, text))
    if not c:
        c = Counter(int(y) for y in re.findall(r"(?<!\d)(20[2-3]\d)(?!\d)", text))
    return c.most_common(1)[0][0] if c else None


def apply_tahun(text: str, unit: Unit, rng: random.Random, cfg: dict) -> list[Edit]:
    """TAHUN_LAMA: semua kemunculan tahun anggaran di isi unit diganti tahun lama."""
    ta = detect_ta_year(text)
    if ta is None or unit.id not in cfg.get("tahun_units", []):
        return [Edit(unit.label_end, unit.end, text[unit.label_end:unit.end], "main", unit.id)]
    old = ta - rng.choice(cfg.get("tahun_mundur", [1, 2]))
    end = unit.end
    if unit.id == "I.Q":                  # rentang I.Q bisa ikut mencakup bab Analisis Biaya-Manfaat; jangan sentuh
        for rx in cfg["heading_patterns"].get("cba", []):
            m = re.search(r"^[ \t]*#*[ \t]*(?:[A-Za-z0-9]{1,3}[.)][ \t]*)?" + rx, text[unit.label_end:end], FLAGS)
            if m:
                end = unit.label_end + m.start()
    body = text[unit.label_end:end]
    new_body = re.sub(rf"(?<!\d){ta}(?!\d)", str(old), body)
    return [Edit(unit.label_end, end, new_body, "main", unit.id, info={"ta": ta, "old": old})]


def apply_edits(text: str, edits: list[Edit]) -> tuple[str, list[Edit]]:
    """Terapkan semua edit (urut posisi), hitung offset cacat; rapikan >2 newline di titik penghapusan."""
    es = sorted(edits, key=lambda e: (e.start, e.end))
    out: list[str] = []
    cur = 0
    outlen = 0
    for i, e in enumerate(es):
        if e.start < cur:
            raise ValueError(f"Edit tumpang tindih di {e.start} (unit {e.unit_id})")
        out.append(text[cur:e.start])
        outlen += e.start - cur
        if e.new == "":
            joined = "".join(out)
            left = len(joined) - len(joined.rstrip("\n"))
            right = len(text[e.end:]) - len(text[e.end:].lstrip("\n"))
            limit = (es[i + 1].start if i + 1 < len(es) else len(text)) - e.end
            excess = left + right - 2
            if excess > 0:
                e.end += max(0, min(excess, right, limit))
        e.ns = outlen
        out.append(e.new)
        outlen += len(e.new)
        e.ne = outlen
        cur = e.end
    out.append(text[cur:])
    return "".join(out), es


# =============================================================================
# RESIDUAL MENTIONS
# =============================================================================
def find_residual_mentions(text: str, unit: Unit, an: Analysis, limit: int = 8) -> list[dict]:
    """Cari nilai target yang masih disebut di tempat lain (kutipan 60 karakter + section)."""
    body = text[unit.label_end:unit.end]
    v = MASK_PAT.sub(" ", body)
    v = re.sub(r"<br\s*/?>", " ", v).replace("|", " ")
    v = re.sub(r"\s+", " ", v).strip(" :-.")
    if not v or len(v) > 200 or unit.kind == "sign":
        return []
    cands = []
    if re.search(r"\d{2,}", v) or len(v.split()) >= 2:
        cands.append(v)
    for m in re.finditer(r"\d[\d.,]*(?:\s*\([^)]{1,30}\))?(?:\s+[A-Za-z]{2,})?", v):
        t = m.group(0).strip(" .,")
        if len(re.findall(r"\d", t)) >= 2 and t not in cands:
            cands.append(t)
    out, seen = [], set()
    for cand in cands[:3]:
        pat = r"(?<![\w])" + r"\s+".join(re.escape(t) for t in cand.split()) + r"(?![\w])"
        for m in re.finditer(pat, text, re.IGNORECASE):
            if unit.start <= m.start() < unit.end:
                continue
            key = m.start()
            if key in seen:
                continue
            seen.add(key)
            ex = re.sub(r"\s+", " ", text[max(0, m.start() - 20):m.start() + 40]).strip()[:60]
            out.append({"section": section_of(an, m.start()), "kutipan": ex})
            if len(out) >= limit:
                return out
    return out


# =============================================================================
# PERENCANAAN
# =============================================================================
def _body_type(text: str, u: Unit) -> str:
    b = text[u.label_end:u.end]
    if has_table(b):
        return "table"
    chars = [c for c in b if not c.isspace()]
    if chars and sum(c.isdigit() for c in chars) / len(chars) > 0.3:
        return "number"
    return "text"


def _excluded(uid: str, ex: set[str]) -> bool:
    par = UNIT_PARENT.get(uid)
    return any(uid == x or uid.startswith(x + ".") or par == x for x in ex)


def _related(units: dict, a: str, b: str) -> bool:
    if a == b:
        return True
    if UNIT_PARENT.get(a) == b or UNIT_PARENT.get(b) == a:
        return True
    if {a, b} == {"I.S", "I.T"}:
        return True
    ua, ub = units[a], units[b]
    return ua.start < ub.end and ub.start < ua.end


def build_edits(text: str, units: dict, method: str, ids: list[str], seed: int, cfg: dict) -> list[Edit]:
    rng = random.Random(seed)
    if method == M_TUKAR:
        return apply_tukar(text, units[ids[0]], units[ids[1]])
    u = units[ids[0]]
    if method == M_JUDUL:
        return apply_judul(text, units, u) if judul_applicable(text, u, cfg) else \
            [Edit(u.start, u.start, "", "main", u.id)]
    if method == M_TAHUN:
        return apply_tahun(text, u, rng, cfg)
    if method == M_HAPUS:
        return apply_hapus(text, u)
    if method == M_PLACEHOLDER:
        return apply_placeholder(text, u, rng, cfg)
    return apply_simbol(text, u, rng, cfg)


def _changes(text: str, edits: list[Edit]) -> bool:
    return any(text[e.start:e.end] != e.new for e in edits)


def plan_defects(text: str, units: dict, gaps: dict, rng: random.Random, usage: Counter,
                 quotas: dict, exclude: set[str], cfg: dict, name: str = "") -> list[dict]:
    """Pilih target dengan penyeimbang pemakaian (butir x metode) lintas file."""
    valid = [u for u in UNIT_ORDER
             if units.get(u) is not None and u not in gaps and not _excluded(u, exclude)]
    chosen: list[str] = []
    plan: list[dict] = []

    def free(uid):
        return all(not _related(units, uid, c) for c in chosen)

    # 1. TUKAR_ISI (pasangan)
    for _ in range(quotas.get(M_TUKAR, 0)):
        cands = [u for u in valid if u in SWAPPABLE and free(u)
                 and text[units[u].label_end:units[u].end].strip()]
        pairs = []
        for i, a in enumerate(cands):
            for b in cands[i + 1:]:
                if _related(units, a, b):
                    continue
                if text[units[a].label_end:units[a].end] == text[units[b].label_end:units[b].end]:
                    continue
                diff = _body_type(text, units[a]) != _body_type(text, units[b])
                pairs.append((0 if diff else 1, usage[(a, M_TUKAR)] + usage[(b, M_TUKAR)], rng.random(), a, b))
        if not pairs:
            log.warning("[%s] pasangan TUKAR_ISI yang valid tidak cukup; kuota dikurangi.", name)
            break
        pairs.sort()
        _, _, _, a, b = pairs[0]
        plan.append({"method": M_TUKAR, "ids": [a, b], "seed": rng.getrandbits(32)})
        chosen += [a, b]
    # 2. metode lain (urutan dikocok agar tidak ada metode yang selalu memilih lebih dulu)
    seq = [M_HAPUS] * quotas.get(M_HAPUS, 0) + [M_PLACEHOLDER] * quotas.get(M_PLACEHOLDER, 0) \
        + [M_SIMBOL] * quotas.get(M_SIMBOL, 0) + [M_JUDUL] * quotas.get(M_JUDUL, 0) \
        + [M_TAHUN] * quotas.get(M_TAHUN, 0)
    rng.shuffle(seq)
    for m in seq:
        cands = [u for u in valid if free(u)]
        if m == M_JUDUL:
            cands = [u for u in cands if judul_applicable(text, units[u], cfg)]
        elif m == M_TAHUN:
            cands = [u for u in cands if u in cfg.get("tahun_units", [])]
        cands.sort(key=lambda u: (usage[(u, m)], usage[(u, "*")], rng.random()))
        picked = False
        for u in cands:
            seed = rng.getrandbits(32)
            if _changes(text, build_edits(text, units, m, [u], seed, cfg)):
                plan.append({"method": m, "ids": [u], "seed": seed})
                chosen.append(u)
                picked = True
                break
        if not picked and m in (M_JUDUL, M_TAHUN):
            alt = [M_HAPUS, M_PLACEHOLDER, M_SIMBOL]
            rng.shuffle(alt)
            for m2 in alt:
                cands = [u for u in valid if free(u)]
                cands.sort(key=lambda u: (usage[(u, m2)], usage[(u, "*")], rng.random()))
                for u in cands:
                    seed = rng.getrandbits(32)
                    if _changes(text, build_edits(text, units, m2, [u], seed, cfg)):
                        plan.append({"method": m2, "ids": [u], "seed": seed})
                        chosen.append(u)
                        picked = True
                        break
                if picked:
                    log.info("[%s] %s tidak bisa diterapkan; diganti %s.", name, m, m2)
                    break
        if not picked:
            log.warning("[%s] unit valid kurang untuk metode %s; kuota dikurangi.", name, m)
    for it in plan:
        for uid in it["ids"]:
            usage[(uid, it["method"])] += 1
            usage[(uid, "*")] += 1
    return plan


# =============================================================================
# PROSES SATU TEKS
# =============================================================================
@dataclass
class FileResult:
    source: str = ""
    stem: str = ""
    data: Any = None
    key: str = ""
    text: str = ""
    new_text: str = ""
    new_data: Any = None
    units: dict = field(default_factory=dict)
    gaps: dict = field(default_factory=dict)
    defects: list = field(default_factory=list)
    error: str = ""
    verify_errors: list = field(default_factory=list)


def process_text(text: str, file_index: int, cfg: dict, checklist: dict, usage: Counter,
                 quotas: dict, exclude: set[str], seed: int, name: str = ""):
    """Locate -> gaps -> plan -> apply. Return (new_text, defects, units, gaps, analysis)."""
    units, an = locate_units(text, cfg, name)
    gaps = detect_preexisting_gaps(text, units)
    rng = random.Random(seed + file_index)
    plan = plan_defects(text, units, gaps, rng, usage, quotas, exclude, cfg, name)
    all_edits: list[Edit] = []
    for i, it in enumerate(plan):
        for e in build_edits(text, units, it["method"], it["ids"], it["seed"], cfg):
            e.item = i
            all_edits.append(e)
    new_text, edits = apply_edits(text, all_edits)
    # buat defect
    defects: list[Defect] = []
    mains = [e for e in edits if e.role == "main"]
    mains.sort(key=lambda e: e.start)
    swap_no = 0
    group_of: dict[int, str] = {}
    for it_i, it in enumerate(plan):
        if it["method"] == M_TUKAR:
            swap_no += 1
            group_of[it_i] = f"S{swap_no:02d}"
    for e in mains:
        u = units[e.unit_id]
        it = plan[e.item]
        ck = checklist.get(u.id, {})
        d = Defect()
        d.checklist_id = u.id
        d.unsur = ck.get("unsur") or u.nama
        d.metode = it["method"]
        d.lokasi_section = section_of(an, u.start)
        d.orig_full = text[e.start:e.end]
        d.def_full = new_text[e.ns:e.ne]
        d.original_text = _trunc(d.orig_full)
        d.defected_text = _trunc(d.def_full)
        d.offset_asli = {"start": e.start, "end": e.end}
        d.offset_defect = {"start": e.ns, "end": e.ne}
        d.expected_feedback = ck.get("feedback", "")
        if it["method"] in (M_JUDUL, M_TAHUN):
            tpl = cfg.get("common_feedback", {}).get(it["method"])
            if tpl:
                d.expected_feedback = tpl.format(unsur=d.unsur, ta=e.info.get("ta", ""), old=e.info.get("old", ""))
        d.edits = [e]
        orig_body = text[u.label_end:u.end]
        notes = []
        stripped = re.sub(r"[\s\W_]+", "", MASK_PAT.sub("", orig_body))
        if MASK_PAT.search(orig_body) and not stripped:
            notes.append("nilai asli ter-mask")
        if u.is_table and it["method"] not in (M_HAPUS, M_JUDUL, M_TAHUN):
            notes.append("unit bertabel: header tabel dipertahankan, sel isi diubah")
        if u.aux.get("fallback"):
            notes.append("unit dikenali lewat tabel risiko (tanpa heading)")
        if it["method"] == M_TUKAR:
            d.swap_group_id = group_of[e.item]
            notes.append("isi ditukar; heading tetap di tempat")
        if it["method"] == M_JUDUL:
            notes.append("judul bagian dihapus; isi tetap ada")
        if it["method"] == M_TAHUN:
            notes.append(f"tahun {e.info.get('ta')} diganti {e.info.get('old')}")
        for ae in [x for x in edits if x.role == "aux" and x.item == e.item]:
            d.edits.append(ae)
            d.additional_edits.append({
                "keterangan": ae.info.get("keterangan", "edit tambahan"),
                "offset_asli": {"start": ae.start, "end": ae.end},
                "offset_defect": {"start": ae.ns, "end": ae.ne},
                "original_text": text[ae.start:ae.end], "defected_text": new_text[ae.ns:ae.ne]})
            notes.append(ae.info.get("keterangan", "edit tambahan"))
        for ae in [x for x in edits if x.role == "annot" and x.item == e.item]:
            d.edits.append(ae)
            word = "tidak valid" if it["method"] == M_SIMBOL else "tidak ada"
            d.additional_edits.append({
                "keterangan": "anotasi tanda tangan/NIP diubah", "offset_asli": {"start": ae.start, "end": ae.end},
                "offset_defect": {"start": ae.ns, "end": ae.ne},
                "original_text": text[ae.start:ae.end], "defected_text": new_text[ae.ns:ae.ne]})
            notes.append(f"anotasi diubah menjadi '{word}'")
        if u.kind == "sign" and not any("anotasi" in n for n in notes) and u.aux.get("annot"):
            a = u.aux["annot"]
            if u.start <= a[0] and a[1] <= u.end:
                word = "tidak valid" if it["method"] == M_SIMBOL else "tidak ada"
                notes.append(f"anotasi di dalam blok diubah menjadi '{word}'")
        d.catatan = "; ".join(notes)
        if it["method"] not in (M_TUKAR, M_JUDUL, M_TAHUN):
            d.residual_mentions = find_residual_mentions(text, u, an)
        defects.append(d)
    # id & pasangan swap
    for i, d in enumerate(defects, 1):
        d.defect_id = f"D{i:02d}"
    by_group: dict[str, list[Defect]] = {}
    for d in defects:
        if d.swap_group_id:
            by_group.setdefault(d.swap_group_id, []).append(d)
    for g in by_group.values():
        if len(g) == 2:
            g[0].swapped_with, g[1].swapped_with = g[1].defect_id, g[0].defect_id
    return new_text, defects, units, gaps, an


# =============================================================================
# VERIFIKASI
# =============================================================================
def _mask_spans(s: str, spans: list[tuple[int, int]]) -> str:
    out, cur = [], 0
    for a, b in sorted(spans):
        out.append(s[cur:a])
        out.append(SENT)
        cur = b
    out.append(s[cur:])
    return "".join(out)


def verify(src_text: str, new_text: str, defects: list[Defect], src_data: Any, new_data: Any,
           key: str, meta: Optional[dict] = None, name: str = "") -> None:
    """Verifikasi otomatis (1-5). Raise DefectVerificationError bila ada masalah."""
    problems: list[str] = []
    # 1. struktur JSON
    if not (isinstance(new_data, dict) and set(new_data) == set(src_data)):
        problems.append("[JSON] struktur key hasil berbeda dari input")
    else:
        for k in src_data:
            if k != key and new_data[k] != src_data[k]:
                problems.append(f"[JSON] key '{k}' berubah padahal bukan teks target")
        if not isinstance(new_data.get(key), str):
            problems.append(f"[JSON] value key '{key}' bukan string")
    if json.loads(json.dumps(new_data, ensure_ascii=False)) != new_data:
        problems.append("[JSON] hasil tidak round-trip")
    spans_o, spans_n = [], []
    for d in defects:
        for e in d.edits:
            # 3. offset
            if src_text[e.start:e.end] != (d.orig_full if e is d.edits[0] else src_text[e.start:e.end]):
                problems.append(f"{d.defect_id}: original_text tidak cocok dengan offset_asli")
            if new_text[e.ns:e.ne] != e.new:
                problems.append(f"{d.defect_id}: defected_text tidak cocok dengan offset_defect")
            spans_o.append((e.start, e.end))
            spans_n.append((e.ns, e.ne))
        if d.orig_full != src_text[d.offset_asli["start"]:d.offset_asli["end"]]:
            problems.append(f"{d.defect_id}: original_text != teks asli pada offset_asli")
        if d.def_full != new_text[d.offset_defect["start"]:d.offset_defect["end"]]:
            problems.append(f"{d.defect_id}: defected_text != teks cacat pada offset_defect")
        # 5. placeholder tanpa mask
        if d.metode in (M_PLACEHOLDER, M_SIMBOL) and MASK_PAT.search(d.def_full):
            problems.append(f"{d.defect_id}: pengganti mengandung token [MASKED ...]")
    # 2. difflib: semua perbedaan harus berada di dalam rentang defect
    ma, mb = _mask_spans(src_text, spans_o), _mask_spans(new_text, spans_n)
    if ma != mb:
        la, lb = ma.splitlines(True), mb.splitlines(True)
        for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, la, lb, autojunk=False).get_opcodes():
            if tag != "equal":
                problems.append(f"perbedaan di luar rentang defect (baris asli {i1 + 1}-{i2}): "
                                f"{_trunc(''.join(la[i1:i2]), 80)!r}")
    # 4. token mask di luar unit target
    if len(MASK_PAT.findall(ma)) != len(MASK_PAT.findall(mb)):
        problems.append("jumlah token [MASKED ...] di luar unit target berubah")
    # metadata (bila sudah ditulis): prefix & offset
    if meta:
        for md in meta.get("defects", []):
            o = src_text[md["offset_asli"]["start"]:md["offset_asli"]["end"]]
            n = new_text[md["offset_defect"]["start"]:md["offset_defect"]["end"]]
            if not o.startswith(md["original_text"].removesuffix("...")):
                problems.append(f"{md['defect_id']}: metadata original_text tidak cocok")
            if not n.startswith(md["defected_text"].removesuffix("...")):
                problems.append(f"{md['defect_id']}: metadata defected_text tidak cocok")
    if problems:
        ids = sorted({p.split(":")[0] for p in problems if re.match(r"D\d+:", p)})
        raise DefectVerificationError(f"{name}: " + " | ".join(problems) + (f" (defect: {', '.join(ids)})" if ids else ""))


# =============================================================================
# PIPELINE & OUTPUT
# =============================================================================
def discover(input_dir: str, recursive: bool, prefer_suffix: Optional[str] = None) -> list[Path]:
    """Cari *.json. Bila prefer_suffix (mis. '_vlm') diberikan, berkas tanpa akhiran itu
    diabaikan jika di folder yang sama sudah ada pasangannya yang berakhiran tersebut."""
    root = Path(input_dir)
    it = root.rglob("*.json") if recursive else root.glob("*.json")
    files = [p for p in it if not (p.stem.endswith("_DEFECT") or p.stem.endswith("_DEFECT_METADATA"))]
    if prefer_suffix:
        have = {(p.parent, p.stem[:-len(prefer_suffix)]) for p in files if p.stem.endswith(prefer_suffix)}
        kept = [p for p in files if p.stem.endswith(prefer_suffix) or (p.parent, p.stem) not in have]
        log.info("prefer_suffix='%s': %d berkas diabaikan karena sudah ada pasangan '%s'.",
                 prefer_suffix, len(files) - len(kept), prefer_suffix)
        files = kept
    return sorted(files, key=lambda p: str(p))


def unique_stems(files: list[Path]) -> dict[Path, str]:
    cnt = Counter(p.stem for p in files)
    out = {}
    for p in files:
        out[p] = p.stem if cnt[p.stem] == 1 else f"{p.parent.name}__{p.stem}"
    return out


def load_rekap_complete(path: str, sheet: Optional[str], file_col: str, tidak_col: str) -> dict[str, int]:
    """Baca REKAP_EVALUASI.xlsx (hasil evaluasi manual/AI). Return {nama_file: nilai_TIDAK}
    untuk setiap baris data (nama file -> jumlah butir berstatus TIDAK). Nama file dipakai
    sebagai kunci kecocokan terhadap berkas *.json pada --input_dir (match persis p.name)
    dan sebagai fallback terhadap stem tanpa ekstensi .json."""
    import openpyxl
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb[sheet] if sheet else wb[wb.sheetnames[0]]
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        raise ValueError(f"Sheet kosong pada {path}")
    header = [("" if c is None else str(c).strip()) for c in rows[0]]
    try:
        fi = header.index(file_col)
    except ValueError:
        raise ValueError(f"Kolom '{file_col}' tidak ditemukan pada header {header}") from None
    try:
        ti = header.index(tidak_col)
    except ValueError:
        raise ValueError(f"Kolom '{tidak_col}' tidak ditemukan pada header {header}") from None
    out: dict[str, int] = {}
    for r in rows[1:]:
        if fi >= len(r) or not r[fi]:
            continue
        name = str(r[fi]).strip()
        raw = r[ti] if ti < len(r) else None
        try:
            tidak = int(raw) if raw not in (None, "") else 0
        except (TypeError, ValueError):
            tidak = 0
        out[name] = tidak
    return out


def _rekap_key(name: str) -> str:
    """Kunci pencocokan nama berkas yang toleran: NFC, huruf kecil, spasi ganda dilipat, tanpa .json,
    tanpa .docx/.pdf/.doc di ujung, dan tanpa akhiran _vlm. Dipakai pada sisi xlsx dan sisi folder."""
    import unicodedata
    k = unicodedata.normalize("NFC", str(name)).replace("\u00a0", " ")
    k = re.sub(r"\s+", " ", k).strip().casefold()
    k = re.sub(r"\.json$", "", k)
    k = re.sub(r"\.(?:docx?|pdf)$", "", k)
    k = re.sub(r"_vlm$", "", k)
    return k.strip()


def filter_by_rekap(files: list[Path], rekap: dict[str, int], max_tidak: int) -> tuple[list[Path], list[dict]]:
    """Pertahankan hanya berkas yang namanya ada di rekap dan nilai TIDAK <= max_tidak.
    Pencocokan: (1) nama persis, (2) stem persis, (3) kunci toleran (_rekap_key)."""
    by_name = {p.name: p for p in files}
    by_stem = {p.stem: p for p in files}
    by_key: dict[str, list[Path]] = {}
    for p in files:
        by_key.setdefault(_rekap_key(p.name), []).append(p)
    kept: list[Path] = []
    rows: list[dict] = []
    matched: set[Path] = set()
    for name, tidak in rekap.items():
        p = by_name.get(name) or by_stem.get(name) or by_stem.get(Path(name).stem)
        if p is None:
            cand = by_key.get(_rekap_key(name), [])
            if len(cand) == 1:
                p = cand[0]
            elif len(cand) > 1:
                rows.append({"nama_file_xlsx": name, "tidak": tidak,
                             "status": "ambigu(%d berkas cocok)" % len(cand)})
                continue
        if p is None:
            rows.append({"nama_file_xlsx": name, "tidak": tidak, "status": "tidak_ditemukan_di_input_dir"})
            continue
        matched.add(p)
        ok = tidak <= max_tidak
        rows.append({"nama_file_xlsx": name, "tidak": tidak, "status": "lengkap" if ok else "dilewati(TIDAK>maks)"})
        if ok:
            kept.append(p)
    for p in files:
        if p not in matched:
            rows.append({"nama_file_xlsx": p.name, "tidak": "", "status": "dilewati(tidak_ada_di_xlsx)"})
    n_target = sum(1 for t in rekap.values() if t <= max_tidak)
    n_miss = sum(1 for r in rows if r["status"].startswith(("tidak_ditemukan", "ambigu")) and r["tidak"] != "" and r["tidak"] <= max_tidak)
    log.info("Filter REKAP_EVALUASI (maks TIDAK=%d): %d berkas akan di-defect dari %d target di xlsx "
             "(%d berkas di folder).", max_tidak, len(kept), n_target, len(files))
    if n_miss:
        log.warning("%d berkas target (TIDAK<=%d) di xlsx TIDAK ditemukan/ambigu di input_dir; "
                    "lihat filter_rekap_xlsx.csv.", n_miss, max_tidak)
    return kept, rows


def write_rekap_filter_report(rows: list[dict], out_dir: Path) -> None:
    with open(out_dir / "filter_rekap_xlsx.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["nama_file_xlsx", "tidak", "status"])
        w.writeheader()
        w.writerows(rows)


def random_quotas(seed: int, file_index: int, lo: int, hi: int, max_swap: int = 1,
                  methods: Optional[list] = None) -> dict:
    """Kuota defect acak per berkas: total operasi defect ~ U[lo, hi], metode diundi seragam.
    Satu operasi TUKAR_ISI = satu pasangan (merusak 2 unit); dibatasi max_swap per berkas.
    Deterministik untuk (seed, file_index) yang sama."""
    rq = random.Random(f"{seed}-count-{file_index}")
    k = rq.randint(lo, hi)
    base = list(methods or ALL_METHODS)          # duplikat = bobot (mis. HAPUS_JUDUL disebut 2x)
    q = {m: 0 for m in base}
    for _ in range(k):
        pool = [m for m in base if m != M_TUKAR or q[M_TUKAR] < max_swap]
        q[rq.choice(pool)] += 1
    return q


def run_pipeline(files: list[Path], loaded: dict, checklist: dict, cfg: dict, args) -> list[FileResult]:
    usage: Counter = Counter()
    quotas = {M_HAPUS: args.n_hapus, M_PLACEHOLDER: args.n_placeholder,
              M_SIMBOL: args.n_simbol, M_TUKAR: args.n_tukar_pair,
              M_JUDUL: getattr(args, "n_judul", 0), M_TAHUN: getattr(args, "n_tahun", 0)}
    exclude = set(args.exclude or [])
    stems = unique_stems(files)
    results: list[FileResult] = []
    for idx, p in enumerate(files):
        r = FileResult(source=p.name, stem=stems[p])
        try:
            if p not in loaded:
                loaded[p] = load_tor(p)
            r.data, r.key, r.text = loaded[p]
            fq = quotas
            rt = getattr(args, "random_total", None)
            if rt:
                fq = random_quotas(args.seed, idx, rt[0], rt[1], max(1, args.n_tukar_pair),
                                   getattr(args, "methods", None))
            r.new_text, r.defects, r.units, r.gaps, an = process_text(
                r.text, idx, cfg, checklist, usage, fq, exclude, args.seed, p.name)
            r.new_data = copy.deepcopy(r.data)
            r.new_data[r.key] = r.new_text
            try:
                verify(r.text, r.new_text, r.defects, r.data, r.new_data, r.key, name=p.name)
            except DefectVerificationError as ve:
                r.verify_errors.append(str(ve))
                log.error("VERIFIKASI GAGAL: %s", ve)
        except Exception as ex:                      # noqa: BLE001 - satu file gagal tidak boleh menghentikan semua
            r.error = f"{type(ex).__name__}: {ex}"
            log.error("ERROR pada file %s: %s", p.name, r.error)
        results.append(r)
    return results


def build_metadata(r: FileResult, defect_name: str, seed: int) -> dict:
    return {
        "source_file": r.source,
        "defect_file": defect_name,
        "seed": seed,
        "total_defect_units": len(r.defects),
        "pre_existing_gaps": [{"checklist_id": k, "keterangan": v} for k, v in r.gaps.items()],
        "defects": [d.to_json() for d in r.defects],
    }


def signature(results: list[FileResult], seed: int) -> str:
    blob = json.dumps([(r.stem, r.new_text, r.error, build_metadata(r, r.stem, seed)) for r in results],
                      ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def write_locator_report(results: list[FileResult], out_dir: Path) -> None:
    with open(out_dir / "locator_report.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["file", "unit_id", "unsur", "ditemukan", "start", "end", "label_end", "is_table",
                    "status", "keterangan"])
        for r in results:
            if r.error:
                w.writerow([r.source, "", "", "", "", "", "", "", "ERROR", r.error])
                continue
            for uid in UNIT_ORDER:
                u = r.units.get(uid)
                st = "pre_existing_gap" if uid in r.gaps else "ok"
                w.writerow([r.source, uid, UNIT_NAMES[uid], "ya" if u else "tidak",
                            u.start if u else "", u.end if u else "", u.label_end if u else "",
                            u.is_table if u else "", st if u else "tidak_ditemukan", r.gaps.get(uid, "")])


def write_outputs(results: list[FileResult], out_dir: Path, seed: int) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    ok = [r for r in results if not r.error and not r.verify_errors]
    for r in ok:
        dname = f"{r.stem}_DEFECT.json"
        with open(out_dir / dname, "w", encoding="utf-8") as f:
            json.dump(r.new_data, f, ensure_ascii=False, indent=2)
        meta = build_metadata(r, dname, seed)
        with open(out_dir / f"{r.stem}_DEFECT_METADATA.json", "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=2)
        # verifikasi ulang dari berkas yang ditulis
        with open(out_dir / dname, encoding="utf-8") as f:
            back = json.load(f)
        with open(out_dir / f"{r.stem}_DEFECT_METADATA.json", encoding="utf-8") as f:
            meta_back = json.load(f)
        try:
            verify(r.text, back[r.key], r.defects, r.data, back, r.key, meta=meta_back, name=r.source)
        except DefectVerificationError as ve:
            r.verify_errors.append(str(ve))
            log.error("VERIFIKASI (berkas tertulis) GAGAL: %s", ve)
    with open(out_dir / "defect_metadata_all.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["source_file", "defect_id", "checklist_id", "unsur", "metode", "lokasi_section",
                    "swap_group_id", "expected_feedback"])
        for r in ok:
            for d in r.defects:
                w.writerow([r.source, d.defect_id, d.checklist_id, d.unsur, d.metode, d.lokasi_section,
                            d.swap_group_id or "", d.expected_feedback])
    with open(out_dir / "coverage_matrix.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["butir"] + [r.source for r in ok])
        for uid in UNIT_ORDER:
            row = [uid]
            for r in ok:
                m = [d.metode + (f"({d.swap_group_id})" if d.swap_group_id else "")
                     for d in r.defects if d.checklist_id == uid]
                row.append(";".join(m))
            w.writerow(row)


def print_summary(results: list[FileResult], dry: bool) -> None:
    print("\n=== RINGKASAN DEFECT PER METODE PER FILE ===")
    tot = Counter()
    for r in results:
        if r.error:
            print(f"- {r.source}: ERROR {r.error}")
            continue
        c = Counter(d.metode for d in r.defects)
        tot.update(c)
        flag = "  [VERIFIKASI GAGAL]" if r.verify_errors else ""
        print(f"- {r.source[:70]}: total={len(r.defects)} " +
              " ".join(f"{m}={c.get(m, 0)}" for m in ALL_METHODS) + flag)
    print("Total: " + " ".join(f"{m}={tot.get(m, 0)}" for m in ALL_METHODS))
    uc = Counter(d.checklist_id for r in results if not r.error for d in r.defects)
    print("Sebaran butir: " + ", ".join(f"{u}:{uc.get(u, 0)}" for u in UNIT_ORDER))


def print_dry(results: list[FileResult]) -> None:
    for r in results:
        print(f"\n##### {r.source}")
        if r.error:
            print("  ERROR:", r.error)
            continue
        for uid in UNIT_ORDER:
            u = r.units.get(uid)
            tag = f"[{u.start}:{u.end}] label_end={u.label_end} tabel={u.is_table}" if u else "TIDAK DITEMUKAN"
            gp = f"  <-- pre_existing_gap: {r.gaps[uid]}" if uid in r.gaps else ""
            print(f"  {uid:6s} {UNIT_NAMES[uid][:34]:34s} {tag}{gp}")
        print("  Rencana defect:")
        for d in r.defects:
            sw = f" swap={d.swap_group_id}<->{d.swapped_with}" if d.swap_group_id else ""
            print(f"   {d.defect_id} {d.checklist_id:6s} {d.metode:24s} {d.lokasi_section[:50]}{sw}")


def filter_complete(files: list[Path], loaded: dict, cfg: dict, max_gaps: int,
                    exclude: set[str]) -> tuple[list[Path], list[dict]]:
    """Pertahankan hanya TOR yang 'lolos' kelengkapan: jumlah unit (I.A-I.T) yang tidak ditemukan
    atau kosong <= max_gaps (0 = harus lengkap). Unit di --exclude tidak dihitung."""
    kept: list[Path] = []
    rep_rows: list[dict] = []
    for p in files:
        try:
            if p not in loaded:
                loaded[p] = load_tor(p)
            text = loaded[p][2]
            units, _ = locate_units(text, cfg, p.name)
            gaps = detect_preexisting_gaps(text, units)
            bad = sorted(u for u in gaps if not _excluded(u, exclude))
        except Exception as ex:                      # noqa: BLE001
            log.error("Filter: %s gagal dibaca: %s", p.name, ex)
            rep_rows.append({"file": p.name, "lolos": "tidak", "jumlah_tidak_lengkap": "",
                             "unit_tidak_lengkap": f"ERROR {type(ex).__name__}: {ex}"})
            continue
        ok = len(bad) <= max_gaps
        if ok:
            kept.append(p)
        rep_rows.append({"file": p.name, "lolos": "ya" if ok else "tidak",
                         "jumlah_tidak_lengkap": len(bad), "unit_tidak_lengkap": " ".join(bad)})
    log.info("Filter kelengkapan (maks %d unit tidak lengkap): %d dari %d TOR lolos.",
             max_gaps, len(kept), len(files))
    return kept, rep_rows


def write_filter_report(rows: list[dict], out_dir: Path) -> None:
    with open(out_dir / "filter_kelengkapan.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["file", "lolos", "jumlah_tidak_lengkap", "unit_tidak_lengkap"])
        w.writeheader()
        w.writerows(rows)


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="Generator defect TOR/KAK (data uji AI pereviu).")
    ap.add_argument("--input_dir")
    ap.add_argument("--recursive", action="store_true")
    ap.add_argument("--prefer_vlm", action="store_true",
                    help="bila ada pasangan berakhiran _vlm, proses hanya versi _vlm (versi biasa diabaikan)")
    ap.add_argument("--vlm_suffix", default="_vlm", help="akhiran nama berkas untuk --prefer_vlm (default _vlm)")
    ap.add_argument("--checklist")
    ap.add_argument("--output_dir")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--n_hapus", type=int, default=2)
    ap.add_argument("--n_placeholder", type=int, default=2)
    ap.add_argument("--n_simbol", type=int, default=2)
    ap.add_argument("--n_tukar_pair", type=int, default=1)
    ap.add_argument("--n_judul", type=int, default=0, help="kuota HAPUS_JUDUL (mode kuota tetap)")
    ap.add_argument("--n_tahun", type=int, default=0, help="kuota TAHUN_LAMA (mode kuota tetap)")
    ap.add_argument("--methods", nargs="+", choices=ALL_METHODS, default=None,
                    help="metode yang boleh diundi pada --random_total (default: keenam metode). "
                         "Sebut lebih dari sekali untuk memberi bobot, mis. HAPUS_JUDUL HAPUS_JUDUL")
    ap.add_argument("--only_complete", action="store_true",
                    help="defect hanya TOR yang lolos kelengkapan (semua unit I.A-I.T ada dan terisi)")
    ap.add_argument("--max_gaps", type=int, default=None,
                    help="toleransi jumlah unit tidak lengkap per TOR (0 = sama dengan --only_complete)")
    ap.add_argument("--random_total", nargs=2, type=int, metavar=("MIN", "MAX"),
                    help="jumlah operasi defect per berkas diacak antara MIN dan MAX (menggantikan --n_hapus/"
                         "--n_placeholder/--n_simbol; --n_tukar_pair jadi batas pasangan TUKAR_ISI per berkas)")
    ap.add_argument("--exclude", nargs="*", default=[], help="ID butir yang dikecualikan, mis. I.A I.B I.S")
    ap.add_argument("--rekap_xlsx",
                    help="path REKAP_EVALUASI.xlsx; bila diisi, hanya berkas yang namanya tercantum di sana "
                         "dengan kolom TIDAK <= --rekap_max_tidak yang di-defect (mengganti/melengkapi "
                         "--only_complete dengan hasil evaluasi di xlsx)")
    ap.add_argument("--rekap_sheet", default=None, help="nama sheet pada --rekap_xlsx (default: sheet pertama)")
    ap.add_argument("--rekap_file_col", default="Nama File", help="nama kolom berisi nama berkas pada --rekap_xlsx")
    ap.add_argument("--rekap_tidak_col", default="TIDAK", help="nama kolom jumlah butir TIDAK pada --rekap_xlsx")
    ap.add_argument("--rekap_max_tidak", type=int, default=0,
                    help="ambang nilai kolom TIDAK agar berkas dianggap lengkap (default 0)")
    ap.add_argument("--dry_run", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--config")
    return ap


def main(argv: Optional[list[str]] = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    args = build_parser().parse_args(argv)
    if args.selftest:
        return selftest()
    if not (args.input_dir and args.checklist and args.output_dir):
        print("Wajib: --input_dir, --checklist, --output_dir (atau gunakan --selftest).", file=sys.stderr)
        return 2
    if args.random_total and not (0 <= args.random_total[0] <= args.random_total[1]):
        print("--random_total MIN MAX harus 0 <= MIN <= MAX.", file=sys.stderr)
        return 2
    cfg = load_config(args.config)
    checklist = load_checklist(args.checklist)
    files = discover(args.input_dir, args.recursive, args.vlm_suffix if args.prefer_vlm else None)
    if not files:
        log.error("Tidak ada *.json di %s", args.input_dir)
        return 2
    log.info("Ditemukan %d berkas TOR.", len(files))
    loaded: dict = {}
    rekap_rows = None
    if args.rekap_xlsx:
        rekap = load_rekap_complete(args.rekap_xlsx, args.rekap_sheet, args.rekap_file_col, args.rekap_tidak_col)
        files, rekap_rows = filter_by_rekap(files, rekap, args.rekap_max_tidak)
        if not files:
            log.error("Tidak ada TOR yang lolos filter --rekap_xlsx.")
            Path(args.output_dir).mkdir(parents=True, exist_ok=True)
            write_rekap_filter_report(rekap_rows, Path(args.output_dir))
            return 2
    filter_rows = None
    mg = 0 if args.only_complete and args.max_gaps is None else args.max_gaps
    if mg is not None:
        files, filter_rows = filter_complete(files, loaded, cfg, mg, set(args.exclude or []))
        if not files:
            log.error("Tidak ada TOR yang lolos filter kelengkapan.")
            Path(args.output_dir).mkdir(parents=True, exist_ok=True)
            write_filter_report(filter_rows, Path(args.output_dir))
            return 2
    results = run_pipeline(files, loaded, checklist, cfg, args)
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    write_locator_report(results, out_dir)
    if rekap_rows is not None:
        write_rekap_filter_report(rekap_rows, out_dir)
    if filter_rows is not None:
        write_filter_report(filter_rows, out_dir)
    if args.dry_run:
        print_dry(results)
        print_summary(results, True)
        log.info("DRY RUN: hanya locator_report.csv yang ditulis ke %s", out_dir)
    else:
        write_outputs(results, out_dir, args.seed)
        # 6. determinisme
        again = run_pipeline(files, loaded, checklist, cfg, args)
        if signature(results, args.seed) != signature(again, args.seed):
            for r in results:
                r.verify_errors.append("determinisme: hasil berbeda pada eksekusi ulang dengan seed sama")
            log.error("UJI DETERMINISME GAGAL")
        else:
            log.info("Uji determinisme: OK (hasil identik pada eksekusi ulang).")
        print_summary(results, False)
    bad = [r for r in results if r.error or r.verify_errors]
    if bad:
        print("\n=== LAPORAN KEGAGALAN ===")
        for r in bad:
            print(f"- {r.source}: {r.error or ' || '.join(r.verify_errors)}")
        return 1
    return 0


# =============================================================================
# SELFTEST (string sintetis, tanpa file contoh)
# =============================================================================
_MINI_TEXT = """# TOR ( TERM OF REFERENCE ) LAYANAN CONTOH

[MASKED DATA]

Kementerian Negara/Lembaga : [MASKED DATA]
Unit Eselon I : [MASKED DATA]
Unit Eselon II : [MASKED DATA]
Program: Program Contoh Pengembangan Sistem
Sasaran Program: Meningkatnya mutu layanan contoh nasional
Indikator Kinerja Program:
1. Persentase layanan contoh yang tersedia
2. Indeks kepuasan pengguna layanan contoh
Kegiatan: Pengembangan layanan aplikasi contoh
Sasaran Kegiatan: Terwujudnya layanan aplikasi contoh yang andal
Indikator Kinerja Kegiatan: Jumlah layanan contoh yang beroperasi
Klasifikasi Rincian Output (KRO): AAG - Layanan Contoh
Indikator KRO: Jumlah layanan
Rincian Output (RO): Layanan Aplikasi Contoh Terpadu
Indikator RO: Jumlah layanan terpadu
Volume RO: 86
Satuan Ukur Keluaran: Layanan

### A. Latar Belakang

#### a. Dasar Hukum

1) Undang-Undang Nomor 1 Tahun 2020 tentang Contoh;
2) Peraturan Presiden Nomor 5 Tahun 2021 tentang Layanan Contoh.

#### b. Gambaran Umum

Kegiatan ini menyediakan 86 layanan aplikasi contoh terpadu bagi [MASKED SATKER] dan masyarakat.
Layanan diharapkan meningkatkan efisiensi pelayanan publik secara nasional.

### B. Penerima Manfaat

Penerima manfaat adalah pemerintah daerah sebanyak 514 kabupaten/kota.

### C. Strategi Pencapaian Keluaran

#### 1. Metode Pelaksanaan

Pelaksanaan dilakukan secara swakelola tipe I oleh unit kerja terkait.

#### 2. Tahapan dan Waktu Pelaksanaan

Tahapan dan waktu pelaksanaan (workplan) dilakukan sebagai berikut:

| Kegiatan | Bulan |
| --- | --- |
| 1. Persiapan | 1 |
| 2. Pelaksanaan | 2, 3, 4 |

### D. Kurun Waktu Pencapaian Keluaran

Kegiatan ini akan dicapai dalam waktu 12 (dua belas) bulan.

### E. Biaya yang Diperlukan

Biaya kegiatan sebesar Rp200.000.000,- yang bersumber dari PNBP.

### F. Manajemen Risiko

Risiko yang mungkin terjadi antara lain keterlambatan:

| No | Identifikasi Risiko | Mitigasi | PIC |
| --- | --- | --- | --- |
| 1 | Jadwal tidak sesuai | Monitoring berkala | [MASKED PIC] |

Jakarta, 22 Mei 2026
[MASKED DATA]

[Tanda tangan: ada (digital); Penanggung jawab: ada; NIP: ada]

[MASKED DATA­PEJABAT­10.06]
NIP. 119495595542606867
"""

_MINI_TABLE_HDR = """# TOR

| Kementerian Negara/ Lembaga | : | [MASKED DATA] |
| --- | --- | --- |
| Unit Eselon I/II | : | [MASKED DATA] |
| Program | : | Program Contoh |
| Sasaran Program | : | - |
| Volume RO | : | 3 |

## A. LATAR BELAKANG

### 1) Dasar Hukum

Isi dasar hukum yang cukup panjang untuk uji.

### 2) Gambaran Umum

Gambaran umum untuk uji dengan angka 3 laporan.

## B. PENERIMA MANFAAT

Pemerintah daerah dan masyarakat umum.

## H. Manajemen Risiko

| Peristiwa Risiko | Penyebab |
| --- | --- |
| Terlambat | SDM kurang |

### I. Pengesahan Penanggung Jawab Kegiatan

| Penanggung Jawab Kegiatan |  |
| --- | --- |
|  |  |
| [MASKED DATA] |  |
| NIP. | [MASKED DATA­NIP­16] |
"""


def selftest() -> int:
    """Uji keempat metode defect pada TOR mini sintetis + verifikasi + determinisme."""
    cfg = load_config(None)
    n_ok = 0

    def check(cond, msg):
        nonlocal n_ok
        if not cond:
            raise AssertionError("SELFTEST GAGAL: " + msg)
        n_ok += 1

    # --- locator pada TOR mini 1
    units, an = locate_units(_MINI_TEXT, cfg, "mini1")
    for uid in UNIT_ORDER:
        check(units[uid] is not None, f"unit {uid} harus ditemukan pada TOR mini 1")
    t = _MINI_TEXT
    check(t[units["I.K"].start:units["I.K"].end] == "Volume RO: 86", "locator I.K")
    check(t[units["I.C"].start:units["I.C"].end].startswith("Program: Program Contoh"), "locator I.C tepat 'Program'")
    check("2. Indeks kepuasan" in t[units["I.E"].start:units["I.E"].end], "I.E mencakup daftar bernomor")
    check("Unit Eselon II" in t[units["I.B"].start:units["I.B"].end], "I.B menggabungkan Eselon I & II")
    check("Ruang" not in t[units["I.N"].start:units["I.N"].end], "I.N tidak menyentuh Ruang Lingkup")
    check("| Kegiatan | Bulan |" in t[units["I.O.3"].start:units["I.O.3"].end], "I.O.3 memuat tabel workplan")
    check("Identifikasi Risiko" in t[units["I.R"].start:units["I.R"].end], "I.R memuat tabel risiko")
    check(t[units["I.T"].start:units["I.T"].end] == "NIP. 119495595542606867", "locator I.T")
    check("Jakarta, 22 Mei 2026" in t[units["I.S"].start:units["I.S"].end], "locator I.S")
    check(units["I.O.2"].end <= units["I.O.3"].start, "I.O.2 sebelum I.O.3")
    # --- locator pada TOR mini 2 (header berbentuk tabel, tanpa beberapa bab)
    units2, _ = locate_units(_MINI_TABLE_HDR, cfg, "mini2")
    check(units2["I.A"] is not None and units2["I.A"].aux["row"], "I.A bentuk baris tabel")
    check(units2["I.O.3"] is None and units2["I.P"] is None, "unit yang tidak ada => None (tidak crash)")
    check(units2["I.S"] is not None and units2["I.S"].aux["head_form"], "I.S bentuk heading Pengesahan")
    gaps2 = detect_preexisting_gaps(_MINI_TABLE_HDR, units2)
    check("I.D" in gaps2 and "I.P" in gaps2, "baseline gap: Sasaran Program '-' dan unit tidak ada")

    # --- uji tiap fungsi defect secara terpisah
    ck = {u: {"unsur": UNIT_NAMES[u], "feedback": f"fb {u}"} for u in UNIT_ORDER}

    def run_single(method, ids, text=_MINI_TEXT):
        us, a = locate_units(text, cfg, "st")
        edits = build_edits(text, us, method, ids, 123, cfg)
        for e in edits:
            e.item = 0
        new, es = apply_edits(text, edits)
        ds = []
        for e in es:
            if e.role == "main":
                d = Defect(checklist_id=e.unit_id, metode=method, orig_full=text[e.start:e.end],
                           def_full=new[e.ns:e.ne], edits=[e] + [x for x in es if x.role in ("annot", "aux")])
                d.offset_asli = {"start": e.start, "end": e.end}
                d.offset_defect = {"start": e.ns, "end": e.ne}
                ds.append(d)
        data = {"context": text, "x": 1}
        nd = {"context": new, "x": 1}
        verify(text, new, ds, data, nd, "context", name="selftest")
        return new, ds

    new, _ = run_single(M_HAPUS, ["I.K"])
    check("Volume RO" not in new and new.count("\n\n\n") == _MINI_TEXT.count("\n\n\n"), "HAPUS I.K rapi")
    new, _ = run_single(M_HAPUS, ["I.R"])
    check("Manajemen Risiko" not in new and "Identifikasi" not in new, "HAPUS I.R menghapus heading+tabel")
    new, _ = run_single(M_PLACEHOLDER, ["I.Q"])
    check("### E. Biaya yang Diperlukan" in new and "Rp200.000.000" not in new, "PLACEHOLDER I.Q label tetap")
    new, _ = run_single(M_PLACEHOLDER, ["I.O.3"])
    check("| Kegiatan | Bulan |" in new and "Persiapan" not in new, "PLACEHOLDER tabel: header tetap, sel kosong")
    new, ds = run_single(M_SIMBOL, ["I.L"])
    check(new.count("Satuan Ukur Keluaran:") == 1 and "Layanan\n" not in new.split("Satuan Ukur Keluaran:")[1][:12],
          "SIMBOL I.L label tetap")
    new, _ = run_single(M_SIMBOL, ["I.R"])
    check("Identifikasi Risiko" in new and "Monitoring berkala" not in new, "SIMBOL tabel risiko")
    new, ds = run_single(M_TUKAR, ["I.M.2", "I.P"])
    check("### D. Kurun Waktu Pencapaian Keluaran\n\n1) Undang-Undang" in new, "TUKAR: isi Dasar Hukum pindah ke Kurun Waktu")
    check("#### a. Dasar Hukum\n\nKegiatan ini akan dicapai" in new, "TUKAR: heading Dasar Hukum tetap")
    new, ds = run_single(M_HAPUS, ["I.T"])
    check("NIP. 1194" not in new and "NIP: tidak ada" in new, "HAPUS I.T mengubah anotasi")
    new, ds = run_single(M_SIMBOL, ["I.S"])
    check("Penanggung jawab: tidak valid" in new and "NIP: ada" in new, "SIMBOL I.S: anotasi 'tidak valid'")
    new, ds = run_single(M_PLACEHOLDER, ["I.S"])
    check("Jakarta, 22 Mei 2026" not in new and "Penanggung jawab: tidak ada" in new, "PLACEHOLDER I.S")
    # tabel-header & S bentuk heading
    new, _ = run_single(M_HAPUS, ["I.A"], _MINI_TABLE_HDR)
    check("Kementerian Negara" not in new, "HAPUS baris tabel header")
    new, _ = run_single(M_PLACEHOLDER, ["I.C"], _MINI_TABLE_HDR)
    check(new.count("| Program |") == 1 and "Program Contoh" not in new, "PLACEHOLDER baris tabel header")
    new, _ = run_single(M_SIMBOL, ["I.S"], _MINI_TABLE_HDR)
    check("### I. Pengesahan" in new and "| Penanggung Jawab Kegiatan |" in new, "SIMBOL I.S bentuk heading")

    # --- common problem
    check(detect_ta_year(_MINI_TEXT.replace("LAYANAN CONTOH", "LAYANAN CONTOH TA 2027")) == 2027, "deteksi TA")
    new, ds = run_single(M_JUDUL, ["I.M.1"])
    check("Latar Belakang" not in new and "### a. Dasar Hukum" in new and "### b. Gambaran Umum" in new
          and "1) Undang-Undang" in new, "HAPUS_JUDUL I.M.1: judul hilang, anak sejajar, isi tetap")
    new, ds = run_single(M_JUDUL, ["I.O.1"])
    check("Strategi Pencapaian" not in new and "### 1. Metode Pelaksanaan" in new and "swakelola" in new,
          "HAPUS_JUDUL I.O.1: langsung Metode Pelaksanaan")
    new, ds = run_single(M_JUDUL, ["I.O.3"])
    check("Tahapan dan Waktu Pelaksanaan" not in new and "| Kegiatan | Bulan |" in new
          and "### C. Strategi" in new, "HAPUS_JUDUL I.O.3: tabel timeline tetap, sub-judul hilang")
    tt = _MINI_TEXT.replace("LAYANAN CONTOH", "LAYANAN CONTOH TA 2027").replace(
        "dalam waktu 12 (dua belas) bulan.", "dalam waktu 12 (dua belas) bulan, Januari-Desember 2027.")
    new, ds = run_single(M_TAHUN, ["I.P"], tt)
    check("Desember 2027" not in new and re.search(r"Desember 202[56]", new) and "TA 2027" in new,
          "TAHUN_LAMA I.P: hanya tahun di unit yang berubah")

    # --- pipeline penuh + determinisme + kuota
    class A:  # args tiruan
        seed, n_hapus, n_placeholder, n_simbol, n_tukar_pair, exclude = 42, 2, 2, 2, 1, []
    d = Path("/tmp/_defect_selftest")
    d.mkdir(exist_ok=True)
    p1, p2 = d / "a.json", d / "b.json"
    p1.write_text(json.dumps({"context": _MINI_TEXT, "meta": {"k": 1}}), encoding="utf-8")
    p2.write_text(json.dumps({"context": _MINI_TEXT.replace("86", "99")}), encoding="utf-8")
    ld = {p1: load_tor(p1), p2: load_tor(p2)}
    res = run_pipeline([p1, p2], ld, ck, cfg, A)
    for r in res:
        check(not r.error and not r.verify_errors, f"pipeline {r.source}: {r.error} {r.verify_errors}")
        check(len(r.defects) == 8, f"kuota 8 unit cacat, dapat {len(r.defects)}")
        c = Counter(x.metode for x in r.defects)
        check(c[M_HAPUS] == 2 and c[M_PLACEHOLDER] == 2 and c[M_SIMBOL] == 2 and c[M_TUKAR] == 2, f"kuota metode {c}")
        grp = [x for x in r.defects if x.swap_group_id]
        check(len(grp) == 2 and grp[0].swapped_with == grp[1].defect_id, "pasangan swap")
        check(MASK_PAT.findall(r.new_text).__len__() <= MASK_PAT.findall(r.text).__len__(), "mask tidak bertambah")
        check(r.new_data["meta"] == {"k": 1} if "meta" in r.new_data else True, "key lain dipertahankan")
    again = run_pipeline([p1, p2], ld, ck, cfg, A)
    check(signature(res, 42) == signature(again, 42), "determinisme")
    A.exclude = ["I.A", "I.B", "I.S", "I.M"]
    res3 = run_pipeline([p1], ld, ck, cfg, A)
    ids = {x.checklist_id for x in res3[0].defects}
    check(not (ids & {"I.A", "I.B", "I.S", "I.M.1", "I.M.2", "I.M.3"}), "--exclude dihormati (induk mengecualikan anak)")
    # --- verifikasi harus MENDETEKSI bug: ubah teks di luar rentang defect
    r = res[0]
    broken = r.new_text.replace("Sasaran Program", "Sasaran Programx", 1)
    if broken != r.new_text:
        nd = dict(r.new_data)
        nd[r.key] = broken
        try:
            verify(r.text, broken, r.defects, r.data, nd, r.key, name="negatif")
            check(False, "verify harus gagal pada perubahan di luar rentang")
        except DefectVerificationError:
            n_ok += 1
    print(f"SELFTEST OK ({n_ok} pemeriksaan lulus)")
    return 0


if __name__ == "__main__":
    sys.exit(main())