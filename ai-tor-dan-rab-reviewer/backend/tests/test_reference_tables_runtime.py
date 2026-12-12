"""Tabel SBM/BAS versi ROCAN benar-benar dibaca ``checklist_rab`` Tim A saat RAB dinilai."""
import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.services.ingestion_tor_rab import tima
from app.services.ingestion_tor_rab.errors import ExtractionFailed
from app.services.reference_tables.builtin import BUILTIN, RULES_DIR, TableFile

CHECKLIST_RAB = tima.THIRD_PARTY / "checklist" / "checklist_rab.py"


def test_builtin_tables_are_the_ones_checklist_rab_declares():
    source = CHECKLIST_RAB.read_text(encoding="utf-8")
    sbm = {int(year): (name, basis) for year, name, basis in
           re.findall(r'(\d{4}): \{"path": REF_DIR / "([^"]+)", "dasar": "([^"]+)"\}', source)}
    bas = re.search(r'KEP331_PATH = REF_DIR / "([^"]+)"', source).group(1)

    assert {t.fiscal_year: (t.path.name, t.legal_basis) for t in BUILTIN if t.table_type == "sbm"} == sbm
    assert [t.path.name for t in BUILTIN if t.table_type == "bas"] == [bas]
    assert all(t.path.parent == RULES_DIR and t.path.is_file() for t in BUILTIN)


@pytest.fixture(scope="module")
def crab():
    try:
        module = tima._load().crab
    except ImportError as exc:  # image lokal tanpa dependensi Tim A (babel, geonamescache); CI memasangnya
        pytest.skip(f"modul Tim A tidak dapat dimuat: {exc}")
    original = dict(module.BAS_INFO)
    yield module
    tima.use_reference_tables(module, list(BUILTIN))
    assert module.BAS_INFO == original and sorted(module.SBM_CONFIG) == [2026, 2027]


def leaf(data, number):
    stack = list(data["lampiran"])
    while stack:
        node = stack.pop()
        if node.get("no") == number and "besaran" in node:
            return node
        stack += [child for key in ("bagian_1", "bagian_2", "sub_bagian", "rincian", "bagian") for child in node.get(key) or []
                  if isinstance(child, dict)]
    raise AssertionError(number)


@pytest.fixture
def uploaded(tmp_path):
    """SBM 2027 dengan satu tarif diubah, SBM 2028 baru, dan BAS berisi satu akun."""
    sbm = json.loads((RULES_DIR / "sbm_2027.json").read_text(encoding="utf-8-sig"))
    leaf(sbm, "1.1.1")["besaran"] = 999_000
    (tmp_path / "sbm_2027.json").write_text(json.dumps(sbm), encoding="utf-8")
    (tmp_path / "sbm_2028.json").write_text(json.dumps(sbm), encoding="utf-8")
    bas = {"segments": [{"rows": [{"kode_akun": "521211", "uraian_akun": "Belanja Bahan Uji"},
                                  {"kode_akun": "52", "uraian_akun": "BELANJA BARANG"}]}]}
    (tmp_path / "bas.json").write_text(json.dumps(bas), encoding="utf-8")
    return [TableFile("sbm", 2026, "PMK 32/2025", RULES_DIR / "sbm_2026.json"),
            TableFile("sbm", 2027, "KMK 999/2026", tmp_path / "sbm_2027.json", "v-2027"),
            TableFile("sbm", 2028, "KMK 1/2027", tmp_path / "sbm_2028.json", "v-2028"),
            TableFile("bas", None, "KEP-1/PB/2026", tmp_path / "bas.json", "v-bas")]


def test_the_active_versions_replace_the_tables_checklist_rab_built_at_import(crab, uploaded):
    tima.use_reference_tables(crab, uploaded)

    recs, _vocab = crab.get_sbm_bundle(2027)
    assert next(rec for rec in recs if rec["no"] == "1.1.1")["besaran"] == 999_000
    assert crab.SBM_CONFIG[2027]["dasar"] == "KMK 999/2026"  # tampil sebagai dasar IV.C di rincian
    assert crab.resolve_tahun_sbm(2030) == 2028 and crab.NEGARA_USD_BY_TAHUN[2028]
    assert crab.BAS_INFO == {"521211": {"uraian": "Belanja Bahan Uji", "rusak": False}}


def test_switching_back_to_the_builtin_tables_restores_them(crab, uploaded):
    tima.use_reference_tables(crab, uploaded)
    tima.use_reference_tables(crab, list(BUILTIN))

    recs, _vocab = crab.get_sbm_bundle(2027)
    assert next(rec for rec in recs if rec["no"] == "1.1.1")["besaran"] == 630_000
    assert sorted(crab.SBM_CONFIG) == [2026, 2027] and 2028 not in crab.NEGARA_USD_BY_TAHUN
    assert crab.BAS_INFO == tima.bas_info(RULES_DIR / BUILTIN[-1].path.name) and len(crab.BAS_INFO) > 500


def test_a_version_whose_file_is_missing_falls_back_to_the_builtin_table(crab, uploaded, tmp_path):
    missing = [TableFile("sbm", 2027, "KMK 999/2026", tmp_path / "hilang.json", "v-x"), *uploaded[3:]]

    tima.use_reference_tables(crab, missing)

    assert crab.SBM_CONFIG == {2027: {"path": RULES_DIR / "sbm_2027.json", "dasar": "KMK 296/2026"}}


def test_sbm_items_carry_full_numbers_without_changing_the_source(crab):
    before = (RULES_DIR / "sbm_2026.json").read_bytes()

    tima.use_reference_tables(crab, list(BUILTIN))

    recs, _vocab = crab.get_sbm_bundle(2026)
    numbers = {rec["no"] for rec in recs}
    assert {"31.1.a", "31.1.b", "31.1.c"} <= numbers and not numbers & {"a", "b", "c", "1"}
    assert crab.SBM_CONFIG[2026]["path"].name.startswith("sbm-bernomor-")
    assert (RULES_DIR / "sbm_2026.json").read_bytes() == before


def test_a_copy_that_cannot_be_made_falls_back_to_the_original_file(crab, monkeypatch):
    def broken(*args):
        raise OSError("disk penuh")
    monkeypatch.setattr(tima.sbm_numbers, "numbered_copy", broken)
    monkeypatch.setattr(crab, "_app_reference_tables", None)

    tima.use_reference_tables(crab, list(BUILTIN))

    assert crab.SBM_CONFIG[2026]["path"] == RULES_DIR / "sbm_2026.json"
    monkeypatch.undo()
    crab._app_reference_tables = None


def test_none_keeps_the_tables_in_use(crab, uploaded):
    tima.use_reference_tables(crab, uploaded)
    tima.use_reference_tables(crab, None)

    assert crab.SBM_CONFIG[2027]["dasar"] == "KMK 999/2026"


def test_bas_info_matches_the_one_checklist_rab_builds():
    source = json.loads((RULES_DIR / BUILTIN[-1].path.name).read_text(encoding="utf-8-sig"))
    info = tima.bas_info(BUILTIN[-1].path)

    assert all(len(code) == 6 and code.isdigit() for code in info)
    first = next(row for segment in source["segments"] for row in segment["rows"] if len(str(row["kode_akun"])) == 6)
    assert info[first["kode_akun"]]["uraian"] == first["uraian_akun"].strip()


def test_extract_documents_applies_the_tables_before_reading_the_rab(monkeypatch):
    calls = []
    monkeypatch.setattr(tima, "_load", lambda: SimpleNamespace(crab="crab", ctor=SimpleNamespace(KEY_RULES={})))
    monkeypatch.setattr(tima, "names_for", lambda *args: None)
    monkeypatch.setattr(tima, "detail_references", lambda *args: {})
    monkeypatch.setattr(tima, "use_reference_tables", lambda crab, tables: calls.append(("tables", crab, tables)))
    monkeypatch.setattr(tima, "_extract_tor", lambda *args: calls.append("tor") or (None, None, None, None, None))
    monkeypatch.setattr(tima, "_extract_rab", lambda *args: calls.append("rab") or (None, None))
    tables = [TableFile("bas", None, "KEP", Path("bas.json"))]

    with pytest.raises(ExtractionFailed):
        tima.extract_documents("tor.pdf", "rab.pdf", tables)

    assert calls == [("tables", "crab", tables), "tor", "rab"]
