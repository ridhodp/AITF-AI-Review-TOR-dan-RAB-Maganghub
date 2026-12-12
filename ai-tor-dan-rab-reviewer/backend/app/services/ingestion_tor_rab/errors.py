"""Galat modul ingestion yang pesannya aman ditampilkan ke ROCAN (tanpa path berkas atau isi dokumen)."""


class ExtractionFailed(RuntimeError):
    """Kedua dokumen gagal diekstrak."""
