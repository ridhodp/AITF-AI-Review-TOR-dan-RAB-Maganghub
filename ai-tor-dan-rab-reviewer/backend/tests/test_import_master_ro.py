import csv

import pytest

from scripts.import_master_ro import SourceRO, build_plan, read_renja_assignments


HEADER = ("program", "unit_eselon1", "kegiatan", "unit_eselon2", "kro", "ro")
ROW = ("059.GH-Program RENJA", "01-Sekretariat Jenderal", "0002-Kegiatan RENJA", "07-Unit RENJA",
       "PBM-KRO RENJA", "001-RO RENJA")


def _csv(tmp_path, *rows):
    path = tmp_path / "renja.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(HEADER)
        writer.writerows(rows)
    return path


def test_renja_assigns_maldini_ro_and_skips_summary_and_exact_duplicates(tmp_path):
    summary = (*ROW[:3], "", "", "")
    units, assignments = read_renja_assignments(_csv(tmp_path, summary, ROW, ROW), 2026)
    source = SourceRO(
        kode_lengkap="059.GH.0002.PBM.001", kode_program="059.GH", program="Program Maldini",
        kode_kegiatan="0002", kegiatan="Kegiatan Maldini", kode_kro="PBM", kro="KRO Maldini",
        kode_ro="001", ro="RO Maldini", aktif=True,
    )
    plan, ro_count, unit_count = build_plan([source], units, assignments)
    assert (len(plan), ro_count, unit_count) == (1, 1, 1)
    row, names, active = plan[0]
    assert (row.fiscal_year, row.unit_eselon2_code) == (2026, "07")
    assert row.ro.name == "RO Maldini" and row.ro.code == "001"
    assert names == ("Sekretariat Jenderal", "Unit RENJA") and active


def test_renja_rejects_partially_populated_ro_rows(tmp_path):
    with pytest.raises(ValueError, match="data RO tidak lengkap"):
        read_renja_assignments(_csv(tmp_path, (*ROW[:-1], "")), 2026)
