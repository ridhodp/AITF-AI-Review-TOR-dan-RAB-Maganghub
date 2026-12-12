"""Bagian TOR yang bisa dipilih ROCAN pada item checklist, beserta kata gantinya.

ROCAN memilih bagian dengan nama umum (mis. "Dasar Hukum") di halaman checklist. Judul bagian di TOR
Satker berbeda-beda ("1. Dasar Hukum", "Landasan Hukum", "G. Timeline"), jadi tiap bagian punya daftar
sinonim yang dicocokkan ke ``section_title`` hasil ekstraksi. Sinonim baru cukup ditambahkan di sini.
"""
from __future__ import annotations

import re

# key -> (label di dropdown, sinonim). Sinonim ditulis huruf kecil, tanpa tanda baca.
ALL_TOR = "seluruh_tor"

TOR_SECTIONS: dict[str, tuple[str, tuple[str, ...]]] = {
    # Sampul/kepala TOR: Program, Kegiatan, KRO, dan Rincian Output (kueri "rincian output" Tim B).
    "rincian_output": ("Identitas RO (sampul)", ("rincian output", "kerangka acuan kerja", "term of reference", "awal dokumen")),
    "latar_belakang": ("Latar Belakang", ("latar belakang", "pendahuluan")),
    "dasar_hukum": ("Dasar Hukum", ("dasar hukum", "landasan hukum", "landasan yuridis", "payung hukum")),
    "gambaran_umum": ("Gambaran Umum", ("gambaran umum", "deskripsi umum", "uraian umum")),
    "penerima_manfaat": ("Penerima Manfaat", ("penerima manfaat", "beneficiary", "sasaran manfaat")),
    "ruang_lingkup": ("Ruang Lingkup", ("ruang lingkup", "coverage", "lingkup pekerjaan")),
    "strategi_pencapaian_keluaran": (
        "Strategi Pencapaian Keluaran", ("strategi pencapaian keluaran", "strategi pencapaian output", "strategi pelaksanaan"),
    ),
    "metode_pelaksanaan": ("Metode Pelaksanaan", ("metode pelaksanaan", "metode pelaksanaan kegiatan")),
    "tahapan_waktu_pelaksanaan": (
        "Tahapan dan Waktu Pelaksanaan", ("tahapan dan waktu pelaksanaan", "tahapan kegiatan", "tahapan pelaksanaan"),
    ),
    "kurun_waktu": (
        "Kurun Waktu Pencapaian Keluaran",
        ("kurun waktu", "jangka waktu", "timeline", "jadwal pelaksanaan", "jadwal kegiatan", "waktu pencapaian"),
    ),
    "biaya": (
        "Biaya yang Diperlukan",
        ("biaya yang diperlukan", "biaya dan sumber anggaran", "sumber anggaran", "kebutuhan biaya", "rencana anggaran biaya"),
    ),
    "manajemen_risiko": ("Manajemen Risiko", ("manajemen risiko", "mitigasi risiko", "risiko")),
    "indikator_kinerja": (
        "Indikator Kinerja", ("indikator kinerja", "key performance indicator", "kpi", "indikator keluaran"),
    ),
    "penanggung_jawab": ("Penanggung Jawab", ("penanggung jawab", "pic", "person in charge")),
    "analisis_biaya_manfaat": ("Analisis Biaya Manfaat", ("cost benefit analysis", "analisis biaya manfaat")),
    # Item yang menilai TOR secara keseluruhan (mis. keselarasan dengan kebijakan). Tanpa sinonim: dipilih
    # ROCAN, bukan dicocokkan lewat judul.
    ALL_TOR: ("Seluruh TOR", ()),
}

TOR_SECTION_KEYS = frozenset(TOR_SECTIONS)

# Awalan penomoran judul: "A.", "1.", "1.2", "a)", "IV.", dapat bertumpuk ("1. a)").
_ENUMERATOR = re.compile(r"^\s*(?:\d+(?:\.\d+)*|[A-Za-z]|[ivxlc]+)[.)]\s+", re.IGNORECASE)


def section_options() -> list[dict[str, str]]:
    """Pilihan dropdown di halaman checklist, urut seperti urutan TOR umumnya."""
    return [{"key": key, "label": label} for key, (label, _) in TOR_SECTIONS.items()]


def normalize_title(title: str) -> str:
    """Huruf kecil, tanpa penomoran di depan dan tanpa tanda baca: ``'E. Biaya dan sumber anggaran'`` -> ``'biaya dan sumber anggaran'``."""
    text = title or ""
    while True:
        stripped = _ENUMERATOR.sub("", text, count=1)
        if stripped == text:
            break
        text = stripped
    return re.sub(r"\s+", " ", re.sub(r"[^0-9a-z]+", " ", text.lower())).strip()


def matching_sections(title: str) -> set[str]:
    """Kunci bagian yang cocok dengan judul ``section_title`` (sinonim sebagai kata utuh)."""
    padded = f" {normalize_title(title)} "
    return {key for key, (_, aliases) in TOR_SECTIONS.items() if any(f" {alias} " in padded for alias in aliases)}
