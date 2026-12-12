"""Kutipan TOR dari model: huruf besar/kecil dikembalikan seperti dokumen, dan kutipan deskripsi gambar dikenali."""
import pytest

from app.services.review.documents import parse_tor

TOR = parse_tor([
    {"section_title": "A. Latar Belakang", "context": "Kegiatan **Layanan Kerja Sama** di lingkungan BPSDM Komdigi.\n"
                                                      "[MASKED PIC] bertugas sebagai Pengarah."},
    {"section_title": "B. Jadwal", "context": "[table]\n| No | Kegiatan |\n| --- | --- |\n| 1 | Rapat Koordinasi |\n[/table]"},
    {"section_title": "C. Struktur", "context": "[Gambar] Bagan Organisasi\n[Deskripsi otomatis, perlu verifikasi] Jenis: bagan. "
                                                "Kepala Biro membawahi tiga tim kerja. Teks dalam gambar: Kepala | Tim."},
])


@pytest.mark.parametrize(("quote", "expected"), [
    ("kegiatan layanan kerja sama di lingkungan bpsdm komdigi.", "Kegiatan Layanan Kerja Sama di lingkungan BPSDM Komdigi."),
    ("[masked pic] bertugas sebagai pengarah", "[MASKED PIC] bertugas sebagai Pengarah"),
    ("komdigi. [masked pic]", "Komdigi. [MASKED PIC]"),          # melintasi baris
    ("1 rapat koordinasi", "1 Rapat Koordinasi"),                # melintasi sel tabel
    ("Kegiatan layanan", "Kegiatan layanan"),                    # sudah berhuruf besar: apa adanya
    ("tidak ada di tor", "tidak ada di tor"),
    ("2026", "2026"), ("", ""),
])
def test_a_lowercase_quote_gets_the_letters_of_the_tor(quote, expected):
    assert TOR.cased(quote) == expected


@pytest.mark.parametrize(("quote", "figure"), [
    ("Kepala Biro membawahi tiga tim kerja.", True),
    ("[Deskripsi otomatis, perlu verifikasi] Jenis: bagan.", True),
    ("Kepala | Tim", True),
    ("Bagan Organisasi", False),          # keterangan gambar adalah teks dokumen
    ("Rapat Koordinasi", False),
    ("tidak ada di tor", False),
    ("", False), (None, False), ("...", False),
])
def test_a_quote_only_in_an_automatic_picture_description_is_a_picture(quote, figure):
    assert TOR.from_figure(quote) is figure


def test_a_quote_also_in_the_text_is_not_a_picture():
    tor = parse_tor([{"section_title": "A", "context": "Tim kerja dibentuk."},
                     {"section_title": "B", "context": "[Deskripsi otomatis, perlu verifikasi] Tim kerja dibentuk."}])
    assert tor.from_figure("Tim kerja dibentuk.") is False


def test_a_picture_quote_is_replaced_by_the_picture_mark():
    evidence = {"source": "tor", "quote": "Kepala Biro membawahi tiga tim kerja.", "page": 3}
    TOR.mark_figure(evidence)
    assert evidence == {"source": "tor", "page": 3, "figure": True}

    text = {"source": "tor", "quote": "Rapat Koordinasi"}
    TOR.mark_figure(text)
    assert text == {"source": "tor", "quote": "Rapat Koordinasi"}
    empty = {"source": "tor"}
    TOR.mark_figure(empty)
    assert empty == {"source": "tor"}
