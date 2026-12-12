"""Kategori dokumen acuan yang valid untuk koleksi Qdrant doc_acuan."""

DOC_ACUAN_CATEGORIES: dict[str, str] = {
    "rpjmn":             "RPJMN",
    "rkp":               "Rencana Kerja Pemerintah",
    "renstra":           "Rencana Strategis",
    "sbm_bas":           "Standar Biaya Masukan / BAS",
    "kepmen":            "Keputusan Menteri",
    "pmk":               "Peraturan Menteri Keuangan",
    "perpres":           "Peraturan Presiden",
    "direktif_presiden": "Direktif Presiden",
    "pkpn":              "PKPN",
    "pn":                "Prioritas Nasional",
    "lainnya":           "Lainnya",
}

VALID_CATEGORIES = list(DOC_ACUAN_CATEGORIES.keys())

# Angka SBM/BAS diperiksa Tim 1 dari JSON tabel acuan yang sudah diverifikasi (PRD K-28); dari dokumennya
# hanya teks peraturan (pasal, definisi) yang masuk RAG, bukan baris tabel.
TABLE_ROWS_NOT_EMBEDDED = frozenset({"sbm_bas"})
