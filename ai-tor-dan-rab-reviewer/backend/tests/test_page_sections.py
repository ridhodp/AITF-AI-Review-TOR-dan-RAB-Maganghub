"""Bagian TOR berjudul tertentu yang dicari di teks per halaman (tambahan bagian ekstraktor)."""
from dataclasses import replace

from app.services.review.documents import TorDocument, parse_pages
from app.services.review.page_sections import find_section


def tor(*pages: str) -> TorDocument:
    return replace(TorDocument(sections=()), pages=parse_pages([{"halaman": n, "teks": t} for n, t in enumerate(pages, start=1)]))


def test_a_section_ends_at_a_standard_tor_heading_even_when_its_marker_is_of_another_kind():
    section = find_section(tor("b. Gambaran Umum\nisi\nc. Lokasi\nPelaksanaan di Jabodetabek.\n2. Penerima Manfaat\nPelaku usaha.\nd. Lain"),
                           "Lokasi")

    assert section.title == "Lokasi" and section.pages == (1,) and section.text == "Pelaksanaan di Jabodetabek."


def test_a_numbered_subheading_that_is_not_a_standard_tor_heading_stays_in_the_section():
    section = find_section(tor("C. Coverage\n1. Pusat\n2. Daerah\nD. Penerima Manfaat"), "Coverage")

    assert section.text == "1. Pusat\n2. Daerah"


def test_the_title_must_be_the_whole_heading_line():
    assert find_section(tor("Pelaksanaan di lokasi kantor.\n1. Lokasi Kegiatan\nJakarta"), "Lokasi") is None
    assert find_section(tor("1. Lokasi Kegiatan\nJakarta"), "Lokasi Kegiatan").text == "Jakarta"
