"""Bagian TOR pada item checklist: pencocokan judul dan validasi isian (kontrak §3.7.1)."""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api import checklist_items
from app.core import rbac
from app.models.user import UserRole
from app.schemas.checklist import ChecklistItemWrite
from app.services.checklist_service import _split_requirements
from app.services.review.sections import TOR_SECTION_KEYS, matching_sections, normalize_title, section_options


@pytest.mark.parametrize("title,expected", [
    ("1. Dasar Hukum", {"dasar_hukum"}),
    ("a) Metode Pelaksanaan", {"metode_pelaksanaan"}),
    ("E. Biaya dan sumber anggaran", {"biaya"}),
    ("G. Timeline", {"kurun_waktu"}),
    ("Kurun Waktu Pencapaian Keluaran", {"kurun_waktu"}),
    ("B. Penerima Manfaat / Beneficiary", {"penerima_manfaat"}),
    ("I. KPI ( Key Performance Indicator )", {"indikator_kinerja"}),
    ("H. PIC", {"penanggung_jawab"}),
    ("F. Cost Benefit Analysis", {"analisis_biaya_manfaat"}),
    ("J. Manajemen Risiko", {"manajemen_risiko"}),
    # Judul sampul: Identitas RO (Program, Kegiatan, KRO, RO), kueri "rincian output" Tim B.
    ("KERANGKA ACUAN KERJA/TERM OF REFERENCE (TOR)", {"rincian_output"}),
    ("Awal dokumen", {"rincian_output"}),
])
def test_titles_from_real_tors_match_the_expected_section(title, expected):
    assert matching_sections(title) == expected


def test_enumerators_are_stripped_even_when_stacked():
    assert normalize_title("  2. a) Dasar   Hukum ") == "dasar hukum"


def test_an_alias_must_match_whole_words():
    assert matching_sections("Pendahuluan") == {"latar_belakang"}
    assert matching_sections("Picnic dan sejenisnya") == set()  # "pic" bukan bagian dari "picnic"


def test_options_cover_every_section_and_each_has_aliases():
    assert {option["key"] for option in section_options()} == TOR_SECTION_KEYS


def _write(**extra):
    base = {"display_code": "V.A.1", "section": "I", "method": "llm", "applies_to": "tor", "criterion": "k?", "pass_criteria": "Ada."}
    return ChecklistItemWrite(**{**base, **extra})


def test_a_tor_item_needs_at_least_one_section():
    with pytest.raises(ValidationError, match="Pilih minimal satu bagian TOR"):
        _write()
    with pytest.raises(ValidationError, match="Pilih minimal satu bagian TOR"):
        _write(applies_to="tor_rab", tor_sections=[])


def test_a_rab_item_does_not_need_sections():
    assert _write(applies_to="rab").tor_sections == []


def test_unknown_section_is_rejected_and_duplicates_are_dropped():
    with pytest.raises(ValidationError, match="tidak dikenal: halaman_sampul"):
        _write(tor_sections=["biaya", "halaman_sampul"])
    assert _write(tor_sections=["biaya", "dasar_hukum", "biaya"]).tor_sections == ["biaya", "dasar_hukum"]


def test_sections_move_into_evidence_requirements_not_the_item_itself():
    fields, requirements = _split_requirements(_write(tor_sections=["biaya"]))
    assert requirements == {"tor_sections": ["biaya"]} and "tor_sections" not in fields and "reference_types" not in fields


def test_reference_types_are_only_for_llm_rag_items_and_must_be_known():
    rag = _write(method="llm_rag", tor_sections=["biaya"], reference_types=["pmk", "pmk", "perpres"])
    assert rag.reference_types == ["pmk", "perpres"]
    assert _split_requirements(rag)[1] == {"tor_sections": ["biaya"], "reference_types": ["pmk", "perpres"]}
    with pytest.raises(ValidationError, match="tidak dikenal: undang"):
        _write(method="llm_rag", tor_sections=["biaya"], reference_types=["undang"])
    with pytest.raises(ValidationError, match="hanya untuk pemeriksaan AI dengan dokumen acuan"):
        _write(method="llm", tor_sections=["biaya"], reference_types=["pmk"])

# --- pilihan untuk dropdown ----------------------------------------------------------------

def _options_client(role, active_documents=None):
    from types import SimpleNamespace
    from uuid import uuid4

    from app.core.database import get_db

    db = SimpleNamespace(execute=lambda query: SimpleNamespace(all=lambda: list((active_documents or {}).items())))
    app = FastAPI()
    app.include_router(checklist_items.router, prefix="/api/v1")
    app.dependency_overrides[rbac.get_current_user] = lambda: SimpleNamespace(id=uuid4(), role=role)
    app.dependency_overrides[get_db] = lambda: db
    return TestClient(app)


def test_rocan_reads_the_dropdown_options_for_tor_sections_and_reference_types():
    client = _options_client(UserRole.ROCAN)

    sections = client.get("/api/v1/checklist/items/tor-sections")
    types = client.get("/api/v1/checklist/items/reference-types")

    assert sections.status_code == types.status_code == 200
    assert {"key": "dasar_hukum", "label": "Dasar Hukum"} in sections.json()
    assert {"key": "pmk", "label": "Peraturan Menteri Keuangan", "documents": 0} in types.json()


def test_reference_types_tell_how_many_active_documents_each_has():
    types = _options_client(UserRole.ROCAN, {"pmk": 3}).get("/api/v1/checklist/items/reference-types").json()

    assert {option["key"]: option["documents"] for option in types}["pmk"] == 3
    assert sum(option["documents"] for option in types) == 3


def test_a_satker_can_read_the_option_labels_the_read_only_checklist_needs():
    client = _options_client(UserRole.SATKER)

    assert client.get("/api/v1/checklist/items/tor-sections").status_code == 200
    assert client.get("/api/v1/checklist/items/reference-types").status_code == 200


def test_super_admin_cannot_read_the_options():
    client = _options_client(UserRole.SUPER_ADMIN)

    assert client.get("/api/v1/checklist/items/tor-sections").status_code == 403
    assert client.get("/api/v1/checklist/items/reference-types").status_code == 403


def test_a_satker_cannot_change_the_checklist():
    from uuid import uuid4

    client = _options_client(UserRole.SATKER)
    base = "/api/v1/checklist/items"
    item = {"display_code": "II.Z.1", "section": "II", "criterion": "k?", "pass_criteria": "Ada.", "applies_to": "rab", "method": "llm"}

    forbidden = [
        client.post(base, json=item), client.put(f"{base}/{uuid4()}", json=item), client.delete(f"{base}/{uuid4()}"),
        client.patch(f"{base}/{uuid4()}/status", json={"enabled": False}), client.put(f"{base}/order", json={"item_ids": [str(uuid4())]}),
        client.get(f"{base}/{uuid4()}"),
    ]

    assert [r.status_code for r in forbidden] == [403] * len(forbidden)


def test_the_satker_view_of_the_checklist_keeps_only_active_items_without_internal_fields():
    from app.api.checklist_items import _for_satker

    view = {"checklist_id": "c1", "is_active": True, "missing": ["x"], "items": [
        {"item_id": "a", "display_code": "I.A.1", "enabled": True, "executor": "team1_lapis_a", "parent_item_id": None, "criterion": "k"},
        {"item_id": "b", "display_code": "II.A.1", "enabled": False, "executor": "app", "criterion": "mati"},
        {"item_id": "c", "display_code": "II.B.1", "executor": "app", "criterion": "tanpa status"},
    ]}

    result = _for_satker(view)

    assert [item["item_id"] for item in result["items"]] == ["a", "c"]
    assert all("executor" not in item and "parent_item_id" not in item for item in result["items"])
    assert result["checklist_id"] is None and result["missing"] == [] and result["is_active"] is True
    assert view["items"][0]["executor"] == "team1_lapis_a"  # data asli tidak diubah


# --- aturan isian item (validasi form tambah/ubah) ------------------------------------------

def test_pass_criteria_is_required_because_it_is_the_rubric_the_model_reads():
    for blank in (None, "", "   "):
        with pytest.raises(ValidationError, match="Kriteria lolos wajib diisi"):
            _write(tor_sections=["biaya"], pass_criteria=blank)


def test_inspection_type_is_derived_and_the_removed_fields_are_cleared_when_saving():
    from app.services.checklist_service import _split_requirements

    tor = _split_requirements(_write(tor_sections=["biaya"]))[0]
    rab = _split_requirements(_write(applies_to="rab"))[0]
    both = _split_requirements(_write(applies_to="tor_rab", tor_sections=["biaya"]))[0]

    assert (tor["inspection_type"], rab["inspection_type"], both["inspection_type"]) == ("substance", "substance", "tor_rab_alignment")
    assert tor["instructions"] is None and tor["source"] is None


def test_fields_that_were_removed_from_the_form_are_refused():
    for removed in ({"inspection_type": "substance"}, {"instructions": "x"}, {"source": "PMK"}):
        with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
            _write(tor_sections=["biaya"], **removed)


def test_a_reference_item_cannot_apply_to_the_rab_alone():
    with pytest.raises(ValidationError, match="pilih TOR atau TOR & RAB"):
        _write(method="llm_rag", applies_to="rab")
    assert _write(method="llm_rag", applies_to="tor_rab", tor_sections=["biaya"]).method == "llm_rag"


def test_an_item_code_is_required():
    for blank in (None, "", "   "):
        with pytest.raises(ValidationError, match="display_code"):
            _write(display_code=blank, tor_sections=["biaya"])
    assert _write(display_code="  II.C.1 ", tor_sections=["biaya"]).display_code == "II.C.1"


def test_an_item_code_must_be_unique_and_not_a_team_a_code():
    from app.services.checklist_service import _TIM_A_CODES, ChecklistItemConflict, _require_unique_code

    existing = [
        {"item_id": "a", "display_code": "II.A.1"},
        {"item_id": "b", "display_code": "I.A.1", "builtin": True},
        {"item_id": "c", "display_code": None},
        {"item_id": "d", "display_code": "II.A.1"},  # data lama yang sudah terlanjur kembar
    ]
    _require_unique_code(existing, "V.A.1", reserved=_TIM_A_CODES)
    for code in ("II.A.1", "ii.a.1", "I.A.1 ", "I.M.1", "I.R.1"):
        with pytest.raises(ChecklistItemConflict, match="sudah dipakai"):
            _require_unique_code(existing, code, reserved=_TIM_A_CODES)
    # Mengubah item lain tanpa mengganti kodenya tetap boleh, walau kodenya kembar di data lama; mengganti ke kode terpakai tidak.
    _require_unique_code(existing, "II.A.1", own_id="a", reserved=_TIM_A_CODES)
    with pytest.raises(ChecklistItemConflict):
        _require_unique_code(existing, "I.A.1", own_id="a", reserved=_TIM_A_CODES)
