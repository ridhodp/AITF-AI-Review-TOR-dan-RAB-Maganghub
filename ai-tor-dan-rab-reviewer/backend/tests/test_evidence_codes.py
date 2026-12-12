"""Kode bukti prompt Tim B (T*, R*) di alasan model diganti nama bagian TOR, RAB, atau dokumen acuan."""
import pytest

from app.services.review.evidence_codes import join, page_text, readable_codes
from app.services.review.tim_b import Block

RENSTRA, RPJMN, PMK = "Renstra Komdigi 2025-2029", "RPJMN 2025-2029", "PMK 62/2023"
BLOCKS = [
    Block("T1", "tor", "A. Latar Belakang", "x"),
    Block("T2", "tor", "A. Latar Belakang ", "x"),  # bagian panjang dipotong jadi dua potongan
    Block("T3", "tor", "B. Tujuan", "x"),
    Block("T4", "rab", "RAB", "x"),
    Block("T5", "rab", "RAB", "x"),
    Block("R1", "reference_document", RENSTRA, "x", document_id="d1", pages=(17,)),
    Block("R2", "reference_document", RENSTRA, "x", document_id="d1", pages=(42, 17)),
    Block("R3", "reference_document", RPJMN, "x", document_id="d2", pages=(110,)),
    Block("R4", "reference_document", PMK, "x", document_id="d3"),  # tanpa halaman
    Block("R5", "reference_document", RENSTRA, "x", document_id="d4", pages=(30, 31)),  # dokumen lain, judul sama
]
LATAR, TUJUAN = "bagian TOR 'A. Latar Belakang'", "bagian TOR 'B. Tujuan'"
R1, R1_R2, R3 = f"'{RENSTRA}' (hal. 17)", f"'{RENSTRA}' (hal. 17 dan 42)", f"'{RPJMN}' (hal. 110)"
ALL_R = f"{R1_R2}, {R3}, '{PMK}', dan '{RENSTRA}' (hal. 30–31)"


@pytest.mark.parametrize(("text", "expected"), [
    # rentang: semua potongan di dalamnya, apa pun penulisannya; hanya kode yang dikirim
    ("Acuan R1–R5 tidak menyebut kaitan tersebut.", f"Dokumen acuan {ALL_R} tidak menyebut kaitan tersebut."),
    ("R1-R3 tidak relevan.", f"Dokumen acuan {R1_R2} dan {R3} tidak relevan."),
    ("Lihat R1 s.d. R3.", f"Lihat dokumen acuan {R1_R2} dan {R3}."),
    ("Lihat R1 sampai dengan R2.", f"Lihat dokumen acuan {R1_R2}."),
    ("Lihat R1 hingga R2.", f"Lihat dokumen acuan {R1_R2}."),
    ("Lihat R3—R1.", f"Lihat dokumen acuan {R3} dan {R1_R2}."),
    ("Lihat R1 – R9.", f"Lihat dokumen acuan {ALL_R}."),
    ("Lihat R7–R9.", "Lihat R7–R9."),
    ("Lihat R1 dan R7–R9.", f"Lihat dokumen acuan {R1} dan R7–R9."),
    ("Lihat T3–R1.", f"Lihat {TUJUAN} dan dokumen acuan {R1}."),
    ("Data 2025-2029 dan Renstra 2025-2029.", "Data 2025-2029 dan Renstra 2025-2029."),
    # deret: satu daftar per jenis, tanpa nama ganda
    ("Menurut R1, R2, dan R3 tidak ada.", f"Menurut dokumen acuan {R1_R2} dan {R3} tidak ada."),
    ("Menurut R1/R3 tidak ada.", f"Menurut dokumen acuan {R1} dan {R3} tidak ada."),
    ("Menurut R1 & R3 atau R4.", f"Menurut dokumen acuan {R1}, {R3}, dan '{PMK}'."),
    ("Menurut R1 serta R3.", f"Menurut dokumen acuan {R1} dan {R3}."),
    ("Kutipan (R1, R3) tidak relevan.", f"Kutipan (dokumen acuan {R1} dan {R3}) tidak relevan."),
    ("T1 dan R3 tidak relevan.", f"Bagian TOR 'A. Latar Belakang' dan dokumen acuan {R3} tidak relevan."),
    ("Menurut T1, T2 bagian ini ada.", f"Menurut {LATAR} bagian ini ada."),
    ("T4 dan T5 tidak cocok dengan T3.", f"RAB tidak cocok dengan {TUJUAN}."),
    ("Hanya R5 dan R1 menyebut.", f"Hanya dokumen acuan '{RENSTRA}' (hal. 30–31) dan {R1} menyebut."),
    ("Lihat R1 dan R9.", f"Lihat dokumen acuan {R1} dan R9."),
    # kata pengantar dari model tidak diulang; yang tidak cocok jenisnya dipertahankan
    ("Dokumen acuan R4 tidak relevan.", f"Dokumen acuan '{PMK}' tidak relevan."),
    ("Referensi R3 menyebut PN.", f"Dokumen acuan {R3} menyebut PN."),
    ("Menurut potongan acuan R3 ada.", f"Menurut dokumen acuan {R3} ada."),
    ("Pada bagian T3 tertulis tujuan.", f"Pada {TUJUAN} tertulis tujuan."),
    ("Pada TOR (T3) tertulis tujuan.", f"Pada {TUJUAN} tertulis tujuan."),
    ("Potongan T1 dan R3 berbeda.", f"Bagian TOR 'A. Latar Belakang' dan dokumen acuan {R3} berbeda."),
    ("Pada TOR R3 disebut.", f"Pada TOR dokumen acuan {R3} disebut."),
    ("Tidak ada bukti R3.", f"Tidak ada bukti dokumen acuan {R3}."),
    # T* dan R* harfiah
    ("Tidak ada T* yang menyebut sasaran.", "Tidak ada TOR yang menyebut sasaran."),
    ("semua R* tidak relevan.", "semua dokumen acuan yang diperiksa tidak relevan."),
    ("R1–R* tidak relevan.", "Dokumen acuan yang diperiksa tidak relevan."),
    ("T1 dan T* tidak cocok.", "TOR tidak cocok."),
    ("T* dan R* tidak cocok.", "TOR dan dokumen acuan yang diperiksa tidak cocok."),
    ("T4 dan T* tidak cocok.", "TOR tidak cocok."),  # T* mencakup potongan RAB
    # yang bukan kode bukti dibiarkan
    ("R9 tidak ada.", "R9 tidak ada."),
    ("Acuan R9 dan bagian T8 tidak ada.", "Acuan R9 dan bagian T8 tidak ada."),
    ("T1.2, TW1, RT1, r1, R2D tetap.", "T1.2, TW1, RT1, r1, R2D tetap."),
    ("Pada Triwulan T1 2026 dan Tahap T2 kegiatan dimulai.", "Pada Triwulan T1 2026 dan Tahap T2 kegiatan dimulai."),
    ("Pembayaran termin T3 dan semester T1.", "Pembayaran termin T3 dan semester T1."),
    # huruf kapital hanya di awal kalimat
    ("Lihat T1. R1 tidak relevan.", f"Lihat {LATAR}. Dokumen acuan {R1} tidak relevan."),
    ("Ringkasan:\nT3 menyebut tujuan.", f"Ringkasan:\n{TUJUAN[:1].upper() + TUJUAN[1:]} menyebut tujuan."),
    ("", ""),
])
def test_evidence_codes_become_names_the_user_understands(text, expected):
    assert readable_codes(text, BLOCKS) == expected


def test_without_blocks_nothing_changes():
    assert readable_codes("R1 dan T1 tidak relevan.", []) == "R1 dan T1 tidak relevan."


@pytest.mark.parametrize(("pages", "expected"), [
    ((17,), "17"), ((17, 18), "17–18"), ((17, 17, 42), "17 dan 42"), ((42, 17, 18, 19, 3), "3, 17–19, dan 42"), ((), ""),
])
def test_pages_are_unique_sorted_and_consecutive_ones_are_a_range(pages, expected):
    assert page_text(pages) == expected


def test_lists_are_joined_the_indonesian_way():
    assert [join(parts) for parts in (["a"], ["a", "b"], ["a", "b", "c"])] == ["a", "a dan b", "a, b, dan c"]
