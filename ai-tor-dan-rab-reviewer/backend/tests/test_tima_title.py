"""Judul bagian TOR sebelum judul pertama: bukan nama berkas sementara."""
from types import SimpleNamespace

from app.services.ingestion_tor_rab import tima


def test_a_title_taken_from_the_temporary_file_name_is_replaced():
    assert tima.readable_title("tmpirjuxbd0", "/tmp/tmpirjuxbd0.pdf") == tima.UNTITLED
    assert tima.readable_title("KERANGKA ACUAN KERJA", "/tmp/tmpirjuxbd0.pdf") == "KERANGKA ACUAN KERJA"


def test_the_records_are_built_with_the_readable_title():
    seen = {}
    tor = SimpleNamespace(document_title=lambda doc: ("tmpab12", []),
                          to_llm_records=lambda doc, title: seen.setdefault("title", title) and [])

    tima._records(SimpleNamespace(tor=tor), {"source": {"file": "/tmp/tmpab12.pdf"}})

    assert seen["title"] == "Awal dokumen"
