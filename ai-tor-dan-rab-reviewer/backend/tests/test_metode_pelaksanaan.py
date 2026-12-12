"""Bagian Metode Pelaksanaan TOR (bukti TOR IV.A.1), dibaca dari teks per halaman."""
from dataclasses import replace

from app.services.review.documents import TorDocument, parse_pages
from app.services.review.metode_pelaksanaan import find_section


def tor(*pages: str) -> TorDocument:
    return replace(TorDocument(sections=()), pages=parse_pages([{"halaman": n, "teks": t} for n, t in enumerate(pages, start=1)]))


def test_the_section_runs_from_its_heading_to_the_next_heading_of_the_same_level_skipping_the_table_of_contents():
    section = find_section(tor("DAFTAR ISI\n1. Metode Pelaksanaan ........ 3\n2. Tahapan ........ 4",
                               "D. Strategi\n1. Metode Pelaksanaan\na. Persiapan\n- Rapat\nb. Pelaporan\n2. Tahapan dan Waktu Pelaksanaan\nlain"))

    assert section.title == "Metode Pelaksanaan" and section.pages == (2,)
    assert section.text == "a. Persiapan\n- Rapat\nb. Pelaporan"


def test_the_section_continues_across_pages_and_ends_at_a_chapter_heading():
    section = find_section(tor("7. Metode Pelaksanaan\n1) Perencanaan Bimtek", "2) Pelaksanaan Bimtek\nE. Kurun Waktu\nlain"))

    assert section.pages == (1,) and section.text == "1) Perencanaan Bimtek\n2) Pelaksanaan Bimtek"


def test_only_a_heading_titled_exactly_metode_pelaksanaan_counts():
    for text in ("1. Metode dan Tahapan Pelaksanaan\na. Kajian", "• Metode Pelaksanaan\n• Risiko",
                 "Metode pelaksanaan dari kegiatan ini adalah swakelola."):
        assert find_section(tor(text)) is None
    assert find_section(tor("METODE PELAKSANAAN:\nSwakelola.")).text == "Swakelola."
