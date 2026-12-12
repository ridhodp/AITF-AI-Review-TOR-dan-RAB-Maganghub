"""Aspek yang dinilai LLM Tim B untuk setiap butir Screening 1, satu inference per aspek.

Butir bawaan Tim B (``CHECKLISTS_SCREENING1``) punya satu atau lebih *query*; setiap query adalah satu aspek dengan
pertanyaan dan syarat lolosnya sendiri (mis. II.B.1 = 5W+1H, enam aspek yang di-AND-kan). Kata kunci judul bagian TOR
yang dibaca diambil dari nilai query di konfigurasi itu.

Item tambahan buatan ROCAN tetap satu aspek: pertanyaan = *Pertanyaan pemeriksaan*, syarat lolos = *Kriteria lolos*,
dan bagian TOR dari pilihan *Bagian TOR yang diperiksa* di formulir Checklist.

Teks pertanyaan dan syarat lolos butir bawaan dibaca dari profil prompt adapter yang dipakai (``prompt_profiles``:
``llm_config.json`` untuk allscreen, ``tor_screen1_v84.json`` untuk tor-screen1). Jangan diubah di sini.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.services.retrieval.config import CHECKLISTS_SCREENING1
from app.services.review.prompt_profiles import DEFAULT, PROFILES

NO_CRITERIA = "(tidak ada syarat lolos tertulis; nilai berdasarkan pertanyaan checklist)"
# Baris sesudah syarat lolos item buatan ROCAN tanpa teks khusus (bukan data latih Tim B): tanpa baris ini model menerima
# kata yang cocok di konteks lain sebagai bukti (mis. "DIPA" di tahapan pengusulan anggaran untuk item sumber dana).
# Diuji pada 2 item karangan x 4 dokumen ROCAN (allscreen, 2026-12-06): 6/8 -> 7/8 di dua putaran.
NEW_ITEM_NOTE = ("\nBukti: kutipan TOR yang langsung menjawab pertanyaan checklist. Kata yang sama di konteks lain "
                 "(daftar dokumen, tahapan, nama indikator tanpa isi) bukan bukti.")

# IV.A.1 (keterkaitan TOR dan RAB) seperti ROCAN: kegiatan di bagian Metode Pelaksanaan TOR dibandingkan dengan nama
# komponen RAB. RAB dikirim sebagai daftar nama komponen saja (tanpa rincian belanja dan harga): dengan rincian, model
# menilai setiap baris biaya dan hampir selalu tidak lolos. Dipecah per kelompok komponen hanya bila daftarnya melebihi
# RAB_SUMMARY_CHARS. Bukan data latih Tim B (IV.A.1 tidak ada di llm_config.json).
RAB_SUMMARY_ITEMS = {"IV.A.1"}
# Pertanyaan dan syarat lolos IV.A.1 menggantikan teks checklist ("setiap komponen biaya ... dikaitkan"), yang membuat
# model menuntut dasar setiap baris biaya di TOR. Diuji pada 4 dokumen ROCAN (allscreen, 2026-12-06): 4/4 sesuai ROCAN.
ITEM_TEXTS: dict[str, tuple[str, str]] = {
    "IV.A.1": (
        "Apakah setiap komponen RAB disebut sebagai kegiatan di bagian Metode Pelaksanaan TOR?",
        "Setiap komponen RAB pada evidence disebut sebagai kegiatan di bagian Metode Pelaksanaan TOR dengan nama yang sama "
        "(nama di TOR boleh lebih lengkap, misalnya ditambah tahun). Rincian biaya tidak perlu dijelaskan di TOR. "
        "Tidak lolos bila ada komponen RAB yang tidak disebut di Metode Pelaksanaan.",
    ),
}
# Satu inference harus memuat TOR dan RAB sekaligus: kelompok RAB + bagian Metode Pelaksanaan harus muat dalam satu jendela
# (``tim_b.WINDOW_CHARS``, 8.000 karakter). Dijaga ``test_the_iv_a_1_metode_pelaksanaan_and_a_rab_batch_fit_one_window``.
RAB_SUMMARY_CHARS = 4_000
# Bukti TOR IV.A.1 hanya bagian Metode Pelaksanaan (``metode_pelaksanaan``), dipotong sampai batas ini.
METODE_CHARS = 4_000
# Judul yang dicari langsung di teks halaman TOR (``page_sections``) sebagai tambahan bagian ekstraktor, per (butir,
# aspek). Ekstraktor melebur atau menghilangkan subjudul lokasi ("c. Lokasi", "C. Coverage") dan bisa membaca Metode
# Pelaksanaan kosong; tanpa tambahan ini WHERE/HOW dinilai dari bagian yang tidak memuat jawabannya.
LOCATION_TITLES = ("Lokasi", "Lokasi Pelaksanaan", "Lokasi Kegiatan", "Tempat Pelaksanaan", "Tempat", "Coverage",
                   "Cakupan", "Cakupan Wilayah")
PAGE_TITLES: dict[tuple[str, str], tuple[str, ...]] = {
    ("II.B.1", "WHERE"): (*LOCATION_TITLES, "Metode Pelaksanaan"),
    ("II.B.1", "HOW"): ("Metode Pelaksanaan",),
}
# Batas isi bagian dari teks halaman: judul lokasi biasanya beberapa baris (bila lebih panjang, akhir bagiannya tidak
# terbaca dan isi bagian berikutnya ikut); Metode Pelaksanaan sama dengan IV.A.1.
LOCATION_CHARS = 1_200
PAGE_TITLE_CHARS = {title: LOCATION_CHARS for title in LOCATION_TITLES}
# Tanpa bukti TOR yang diminta, model hanya mengutip RAB dan hasilnya selalu "periksa manual". Blok RAB juga berkode T*,
# jadi TOR disebut lewat atribut ``s``. Kalimat ini instruksi untuk model; ``tim_b.read_answer`` membuangnya dari alasan
# dan saran bila disalin model.
# Baris sendiri berlabel: bila menempel di akhir syarat lolos (mis. sesudah "Saran bila tidak lolos: ..."), model membacanya
# sebagai bagian saran dan menyalinnya ke saran.
RAB_SUMMARY_NOTE = ('\nBukti: wajib memuat kutipan dari evidence TOR (bukan s="RAB") untuk setiap komponen RAB.'
                    " Rincian belanja yang tidak punya dasar di TOR disebut di alasan.")


@dataclass(frozen=True)
class Aspect:
    """Satu inference: pertanyaan, syarat lolos, dan bagian TOR yang dibaca."""

    key: str  # "WHEN"; kosong bila butir hanya punya satu aspek
    question: str
    criteria: str
    # Kata kunci judul bagian TOR (butir bawaan). Kosong: bagian pilihan item (``evidence_requirements.tor_sections``).
    section_keywords: tuple[str, ...] = ()
    # Judul yang juga dicari di teks halaman TOR (``PAGE_TITLES``).
    page_titles: tuple[str, ...] = ()
    # Nama aspek untuk pengguna (mis. "Komponen RAB 051-053"); kosong = ``key``. Tidak masuk prompt.
    title: str = ""

    def label(self, code: str) -> str:
        """Kode di prompt dan di jejak: ``II.B.1-WHEN``, atau ``II.B.2`` untuk butir satu aspek."""
        return f"{code}-{self.key}" if self.key else code


def aspects_for(item: dict[str, Any], texts: dict[tuple[str, str], tuple[str, str]] | None = None) -> list[Aspect]:
    """Aspek yang dinilai untuk item ini, urut seperti di konfigurasi Tim B. ``texts``: ``(kode butir, id query) ->
    (pertanyaan, syarat lolos)`` profil prompt yang dipakai; kosong = profil bawaan."""
    texts = PROFILES[DEFAULT].texts if texts is None else texts
    code = item.get("display_code") or ""
    config = CHECKLISTS_SCREENING1.get(code)
    if config is None:
        if code in ITEM_TEXTS:
            question, criteria = ITEM_TEXTS[code]
        else:
            question = item.get("criterion") or ""
            criteria = ((item.get("pass_criteria") or "").strip() or NO_CRITERIA) + NEW_ITEM_NOTE
        return [Aspect("", question, criteria)]
    queries: dict[str, str] = config.get("queries") or {}
    single = len(queries) == 1
    aspects = []
    for query_id, keywords in queries.items():
        question, criteria = texts.get((code, query_id), (config["teks"], (item.get("pass_criteria") or "").strip() or NO_CRITERIA))
        aspects.append(Aspect("" if single else query_id, question, criteria,
                              tuple(word.strip() for word in keywords.split(",") if word.strip()),
                              page_titles=PAGE_TITLES.get((code, query_id), ())))
    return aspects
