"""Skrip impor item checklist bawaan Tim 1 ke PostgreSQL sungguhan."""
import importlib.util
import json
import sys
from pathlib import Path

import pytest

from app.models.checklist_builtin_item import ChecklistBuiltinItem

pytestmark = pytest.mark.integration

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "import_checklist_builtin_items.py"
_spec = importlib.util.spec_from_file_location("import_checklist_builtin_items", _SCRIPT)
script = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = script  # @dataclass di skrip mencari modulnya di sys.modules
_spec.loader.exec_module(script)


def entry(code, **extra):
    base = {"display_code": code, "section": "I. Format TOR", "inspection_type": "format_completeness",
            "method": "rule", "applies_to": "tor", "criterion": f"Kriteria {code}"}
    return {**base, **extra}


def rows(db):
    db.expire_all()
    return {row.display_code: row for row in db.query(ChecklistBuiltinItem).all()}


def test_import_adds_items_in_file_order_and_running_it_again_changes_nothing(db_session):
    items = script.parse([entry("I.F.1"), entry("IV.T.1", inspection_type="reference_table", method="lookup")])

    first = script.import_items(db_session, items)
    again = script.import_items(db_session, items)

    assert (first.added, first.updated, first.unchanged, first.deactivated) == (2, 0, 0, 0)
    assert (again.added, again.updated, again.unchanged) == (0, 0, 2)
    stored = rows(db_session)
    assert [(code, stored[code].position, stored[code].method) for code in ("I.F.1", "IV.T.1")] == [
        ("I.F.1", 1, "rule"), ("IV.T.1", 2, "lookup")]


def test_updates_keep_the_id_and_items_missing_from_the_file_are_deactivated_not_deleted(db_session):
    script.import_items(db_session, script.parse([entry("I.F.1"), entry("I.F.2")]))
    original_id = rows(db_session)["I.F.1"].id

    summary = script.import_items(db_session, script.parse([entry("I.F.1", criterion="Kriteria baru")]))

    stored = rows(db_session)
    assert (summary.updated, summary.deactivated) == (1, 1)
    assert stored["I.F.1"].id == original_id  # item_id di versi checklist tetap stabil
    assert stored["I.F.1"].criterion == "Kriteria baru"
    assert stored["I.F.2"].is_active is False

    script.import_items(db_session, script.parse([entry("I.F.1", criterion="Kriteria baru"), entry("I.F.2")]))
    assert rows(db_session)["I.F.2"].is_active is True  # muncul lagi di berkas, aktif lagi


def test_dry_run_saves_nothing(db_session):
    summary = script.import_items(db_session, script.parse([entry("I.F.7")]), dry_run=True)

    assert summary.added == 1
    assert "I.F.7" not in rows(db_session)


@pytest.mark.parametrize("raw, message", [
    ([entry("I.F.1"), entry("I.F.1")], "display_code dipakai lebih dari sekali: I.F.1"),
    ([entry("I.F.1", method="manual")], "item ke-1 method"),
    ([entry("IV.B.1", inspection_type="reference_table", method="llm")], "memakai method lookup atau rule"),
    ([entry("I.M.1", method="llm", evidence_requirements={"tor_sections": ["halaman_sampul"]})], "Bagian TOR tidak dikenal"),
    ([entry("I.F.1", method="lookup")], "memakai method rule"),
    ([entry("I.F.1", criterion="  ")], "item ke-1 criterion"),
    ([entry("I.F.1", warna="merah")], "item ke-1 warna"),
    ([entry("I.F.1", applies_to="kak")], "item ke-1 applies_to"),
    ({"display_code": "I.F.1"}, "berkas"),
])
def test_an_invalid_file_is_rejected_with_a_readable_reason(raw, message):
    with pytest.raises(script.InvalidFile, match=message):
        script.parse(raw)


def test_main_reports_a_bad_file_without_touching_the_database(tmp_path, capsys):
    path = tmp_path / "tim1.json"
    path.write_text(json.dumps([entry("I.F.1", inspection_type="substance")]), encoding="utf-8")

    assert script.main([str(path)]) == 1
    assert "Gagal: Berkas tidak valid" in capsys.readouterr().err


def test_a_reference_table_check_may_be_a_rule_but_a_format_check_may_not_be_a_lookup():
    ratio = entry("IV.D.1", inspection_type="reference_table", method="rule", applies_to="rab")

    assert script.parse([ratio])[0].method == "rule"
    with pytest.raises(script.InvalidFile, match="memakai method rule"):
        script.parse([entry("I.F.1", method="lookup")])


def test_a_partial_import_leaves_other_items_active_and_appends_new_ones(db_session):
    script.import_items(db_session, script.parse([entry("I.F.1"), entry("I.F.2")]))

    summary = script.import_items(db_session, script.parse([entry("IV.B.1", inspection_type="reference_table",
                                                                   method="lookup", applies_to="rab")]),
                                  deactivate_missing=False)

    stored = rows(db_session)
    assert (summary.added, summary.deactivated) == (1, 0)
    assert stored["I.F.1"].is_active and stored["I.F.2"].is_active
    assert stored["IV.B.1"].position == 3


def test_a_format_check_may_be_judged_by_the_tim_a_llm():
    item = script.parse([entry("I.M.1", method="llm", evidence_requirements={"tor_sections": ["latar_belakang"]})])[0]

    assert (item.method, item.evidence_requirements) == ("llm", {"tor_sections": ["latar_belakang"]})
