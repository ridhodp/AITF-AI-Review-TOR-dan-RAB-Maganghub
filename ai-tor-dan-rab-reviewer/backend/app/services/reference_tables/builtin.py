"""Tabel acuan bawaan: JSON vendored Tim A yang dipakai bila ROCAN belum mengaktifkan versi lain."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

RULES_DIR = Path(__file__).resolve().parents[3] / "third_party" / "tima" / "checklist" / "rules"
BAS_FILENAME = "KEP-331-2021_Lampiran_II_hal_tercetak_62-122.json"


@dataclass(frozen=True)
class TableFile:
    """Satu tabel yang bisa dibaca ``checklist_rab``; ``version_id`` kosong untuk tabel bawaan."""

    table_type: str  # "sbm" | "bas"
    fiscal_year: int | None  # BAS: None (berlaku untuk semua tahun)
    legal_basis: str
    path: Path
    version_id: str | None = None

    @property
    def key(self) -> tuple[str, int | None]:
        return self.table_type, self.fiscal_year


# Sama dengan ``checklist_rab.SBM_CONFIG`` dan ``KEP331_PATH`` (diuji di test_reference_tables_runtime).
BUILTIN: tuple[TableFile, ...] = (
    TableFile("sbm", 2026, "PMK 32/2025", RULES_DIR / "sbm_2026.json"),
    TableFile("sbm", 2027, "KMK 296/2026", RULES_DIR / "sbm_2027.json"),
    TableFile("bas", None, "KEP-331/PB/2021", RULES_DIR / BAS_FILENAME),
)


def builtin_for(table_type: str, fiscal_year: int | None) -> TableFile | None:
    return next((table for table in BUILTIN if table.key == (table_type, fiscal_year)), None)
