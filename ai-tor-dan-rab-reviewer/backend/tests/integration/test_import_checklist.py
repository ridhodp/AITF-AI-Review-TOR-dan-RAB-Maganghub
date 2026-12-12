"""Skrip pengisi checklist klien (isi tertulis di skrip) ke PostgreSQL sungguhan."""
import importlib.util
import sys
from pathlib import Path
from uuid import uuid4

import pytest

from app.models.category import Category
from app.models.checklist_builtin_item import ChecklistBuiltinItem
from app.models.checklist_version import ChecklistVersion
from app.models.review_request import ReviewRequest, ReviewRequestStatus
from app.models.user import User, UserRole
from app.services import checklist_service as service
from app.services.checklist_order import code_key
from tests.integration.test_results_flow import build_chain

pytestmark = pytest.mark.integration

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "import_checklist.py"
_spec = importlib.util.spec_from_file_location("import_checklist", _SCRIPT)
script = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = script  # @dataclass di skrip mencari modulnya di sys.modules
_spec.loader.exec_module(script)

AI_COUNT = len(script.AI_ITEMS)
BUILTIN_CODES = [item["display_code"] for item in script.BUILTIN_ITEMS]
CODES = ("K1", "K2", "K3", "K4")


@pytest.fixture
def rocan(db_session):
    user = User(username=f"R{uuid4().hex[:12]}", hashed_password="x", role=UserRole.ROCAN)
    db_session.add(user)
    db_session.commit()
    return user


def items(db):
    db.expire_all()
    return service.items_view(db)


def categories(db):
    db.expire_all()
    return {row.code: row for row in db.query(Category).all()}


def versions(db):
    db.expire_all()
    return db.query(ChecklistVersion).count()


def fill(db, code, description="Isi ROCAN", traits=()):
    category = db.get(Category, code)
    category.description = description
    category.traits = list(traits)
    db.commit()


# --- isi skrip ----------------------------------------------------------------------

def test_the_checklist_in_the_script_is_valid_and_complete():
    plan = script.build_plan()

    assert (len(plan.ai), len(plan.builtin)) == (4, 39)
    # Hanya baris workbook yang terlihat; II.B "kerangka logis" (baris tersembunyi) tidak ikut.
    assert [item.display_code for item in plan.ai] == ["II.A.1", "II.B.1", "II.B.2", "IV.A.1"]
    assert not any("kerangka logis" in item.criterion for item in plan.ai)
    codes = [item.display_code for item in plan.ai + plan.builtin]
    assert len(codes) == len(set(codes)), "kode tampilan item checklist harus unik"
    assert BUILTIN_CODES[-3:] == ["IV.B.1", "IV.C.1", "IV.D.1"]
    assert {item.method for item in plan.ai} <= {"llm", "llm_rag"}
    assert {item.method for item in plan.builtin} == {"lookup", "rule", "llm"}
    # Tim A: hanya I.M-I.R yang dinilai LLM; sisa Bagian I dan III rule-based.
    tim_a_llm = [item.display_code for item in plan.builtin if item.method == "llm"]
    assert tim_a_llm == ["I.M.1", "I.M.2", "I.M.3", "I.N.1", "I.O.1", "I.O.2", "I.O.3", "I.P.1", "I.Q.1", "I.R.1"]
    assert all(item.method == "rule" for item in plan.builtin if item.display_code.startswith(("I.", "III.")) and item.display_code not in tim_a_llm)
    # Item buatan ROCAN yang memeriksa TOR wajib menyebut bagian TOR-nya.
    assert all(item.tor_sections for item in plan.ai if item.applies_to in ("tor", "tor_rab"))
    assert set(plan.traits) == set(plan.examples) == set(plan.descriptions) == set(CODES)
    assert all(plan.traits[code] and plan.examples[code] for code in CODES)


@pytest.mark.parametrize("change, message", [
    ({"ai_items": [{**script.AI_ITEMS[0], "method": "rule"}]}, "tidak valid"),
    ({"ai_items": [{**script.AI_ITEMS[0], "criterion": "  "}]}, "tidak valid"),
    ({"traits": {"K1": [" "]}}, "tidak valid"),
])
def test_a_wrong_edit_in_the_script_is_reported_before_touching_the_database(change, message):
    with pytest.raises(script.ImportFailed, match=message):
        script.build_plan(**change)


# --- memasukkan ---------------------------------------------------------------------

def test_the_script_builds_an_active_checklist_and_fills_the_categories(db_session, rocan):
    report = script.run(db_session, script.build_plan(), rocan.username)

    view = items(db_session)
    rows = view["items"]
    assert view["is_active"] is True
    assert [i["display_code"] for i in rows] == sorted([i["display_code"] for i in script.AI_ITEMS] + BUILTIN_CODES, key=code_key)
    assert (report.ai_added, report.builtin.added, report.builtin_added_to_checklist, report.categories_filled) == (AI_COUNT, len(BUILTIN_CODES), len(BUILTIN_CODES), 4)
    first = next(item for item in rows if item["display_code"] == script.AI_ITEMS[0]["display_code"])
    assert (first["criterion"], first["method"], first["applies_to"], first["builtin"], first["enabled"]) == (
        script.AI_ITEMS[0]["criterion"], script.AI_ITEMS[0]["method"], "tor", False, True)
    assert {item["display_code"] for item in rows if item["builtin"]} == set(BUILTIN_CODES)

    stored = categories(db_session)
    for code in CODES:
        assert stored[code].description == script.CATEGORY_DESCRIPTIONS[code]
        assert (stored[code].traits, stored[code].example) == (script.CATEGORY_TRAITS.get(code, []), script.CATEGORY_EXAMPLES.get(code, ""))
    assert stored["K1"].name == "RO Wajib"  # nama kategori tidak diubah


def test_running_it_again_adds_nothing_and_keeps_one_version(db_session, rocan):
    script.run(db_session, script.build_plan(), rocan.username)
    count = versions(db_session)

    again = script.run(db_session, script.build_plan(), rocan.username)

    assert (again.ai_added, again.ai_skipped, again.builtin.added, again.builtin_added_to_checklist) == (0, AI_COUNT, 0, 0)
    assert (again.categories_filled, again.categories_skipped) == (0, 4)
    assert versions(db_session) == count
    assert len(items(db_session)["items"]) == AI_COUNT + len(BUILTIN_CODES)


def test_dry_run_saves_nothing(db_session, rocan):
    report = script.run(db_session, script.build_plan(), rocan.username, dry_run=True)

    assert (report.ai_added, report.builtin.added, report.categories_filled) == (AI_COUNT, len(BUILTIN_CODES), 4)
    assert items(db_session)["items"] == []
    assert db_session.query(ChecklistBuiltinItem).count() == 0
    # Ciri dan contoh sudah diisi migration 0021 (sama dengan skrip); deskripsi belum disimpan.
    assert all(not c.description and c.traits == script.CATEGORY_TRAITS[c.code] for c in categories(db_session).values())


def test_a_checklist_used_by_a_review_gets_one_new_version_for_the_whole_import(db_session, rocan):
    script.run(db_session, script.build_plan(ai_items=script.AI_ITEMS[:1]), rocan.username)
    used_id = items(db_session)["checklist_id"]
    _, _, request, _ = build_chain(db_session)
    request.review_runs[0].checklist_version_id = used_id
    db_session.commit()
    before = versions(db_session)

    script.run(db_session, script.build_plan(), rocan.username)

    view = items(db_session)
    assert view["checklist_id"] != used_id and view["is_active"] is True
    assert versions(db_session) == before + 1  # satu salinan, lalu diubah di tempat
    old = db_session.get(ChecklistVersion, used_id)
    assert [i["display_code"] for i in old.screening_1_items] == sorted(["II.A.1", *BUILTIN_CODES], key=code_key)


def test_rerunning_on_a_checklist_used_by_a_review_creates_no_empty_version(db_session, rocan):
    script.run(db_session, script.build_plan(), rocan.username)
    _, _, request, _ = build_chain(db_session)
    request.review_runs[0].checklist_version_id = items(db_session)["checklist_id"]
    db_session.commit()
    before = versions(db_session)

    script.run(db_session, script.build_plan(), rocan.username)

    assert versions(db_session) == before  # tidak ada yang baru, jadi tidak ada salinan


def test_other_builtin_checks_are_left_alone(db_session, rocan):
    db_session.add(ChecklistBuiltinItem(display_code="T1.9", section="Tim 1", inspection_type="format_completeness",
                                        method="rule", applies_to="tor", criterion="Dari Tim 1", position=5))
    db_session.commit()

    script.run(db_session, script.build_plan(), rocan.username)

    db_session.expire_all()
    rows = {row.display_code: row for row in db_session.query(ChecklistBuiltinItem).all()}
    assert rows["T1.9"].is_active is True
    assert [rows[code].position for code in BUILTIN_CODES] == list(range(6, 6 + len(BUILTIN_CODES)))


# --- akun ----------------------------------------------------------------------------

def test_an_unknown_account_is_reported(db_session, rocan):
    with pytest.raises(script.ImportFailed, match="Akun ROCAN aktif"):
        script.run(db_session, script.build_plan(), "bukanrocan")


def test_without_a_username_the_only_active_rocan_is_used_but_two_must_be_named(db_session, rocan):
    assert script.run(db_session, script.build_plan(), None, dry_run=True).ai_added == AI_COUNT

    other = User(username=f"R{uuid4().hex[:12]}", hashed_password="x", role=UserRole.ROCAN)
    db_session.add(other)
    db_session.commit()

    with pytest.raises(script.ImportFailed, match="sebutkan dengan --username"):
        script.run(db_session, script.build_plan(), None, dry_run=True)
    assert script.run(db_session, script.build_plan(), other.username, dry_run=True).ai_added == AI_COUNT


# --- kategori yang sudah berisi dan --replace -------------------------------------

def legacy_checklist(db, rocan):
    """Checklist uji lama seperti di server: item buatan ROCAN dan kategorisasi versi uji."""
    def old(code, kind="format_completeness", method="rule"):
        return {"item_id": str(uuid4()), "display_code": code, "section": "Uji", "inspection_type": kind,
                "method": method, "executor": "app", "criterion": f"Data uji {code}", "builtin": False, "enabled": True}
    version = ChecklistVersion(nama_versi="Checklist Uji Pipeline v1", is_active=True, created_by=rocan.id,
                               screening_1_items=[old("U.F.1"), old("U.S.1", "substance", "llm_rag")],
                               screening_2_items=[old("S2", "categorization", "llm_rag")])
    db.add(version)
    db.commit()
    return version


def test_without_replace_old_items_and_filled_categories_stay_as_they_are(db_session, rocan):
    legacy_checklist(db_session, rocan)
    fill(db_session, "K1", traits=["Ciri uji"])

    report = script.run(db_session, script.build_plan(), rocan.username)

    view = items(db_session)
    assert all(item["enabled"] for item in view["items"])
    stored = categories(db_session)
    assert (stored["K1"].description, stored["K1"].traits) == ("Isi ROCAN", ["Ciri uji"])
    assert stored["K2"].traits == script.CATEGORY_TRAITS["K2"]  # yang masih kosong tetap diisi
    assert (report.disabled, report.categories_filled, report.categories_skipped) == (0, 3, 1)


def test_replace_switches_off_the_old_items_and_takes_the_script_categories(db_session, rocan):
    legacy_checklist(db_session, rocan)
    fill(db_session, "K1", traits=["Ciri uji"])

    report = script.run(db_session, script.build_plan(), rocan.username, replace=True)

    view = items(db_session)
    enabled = {item["display_code"]: item["enabled"] for item in view["items"] if item["section"] == "Uji"}
    assert enabled == {"U.F.1": False, "U.S.1": False}  # dinonaktifkan, bukan dihapus
    assert all(item["enabled"] for item in view["items"] if item["section"] != "Uji")
    assert "S2" not in [item["display_code"] for item in view["items"]]  # kategorisasi lama tidak tampil
    assert view["is_active"] is True
    assert categories(db_session)["K1"].traits == script.CATEGORY_TRAITS["K1"]
    assert (report.disabled, report.categories_filled) == (2, 4)


def test_replace_again_changes_nothing(db_session, rocan):
    legacy_checklist(db_session, rocan)
    script.run(db_session, script.build_plan(), rocan.username, replace=True)
    count = versions(db_session)

    again = script.run(db_session, script.build_plan(), rocan.username, replace=True)

    assert (again.ai_added, again.disabled, again.categories_filled, again.categories_skipped) == (0, 0, 0, 4)
    assert versions(db_session) == count


def test_replace_dry_run_only_counts(db_session, rocan):
    legacy_checklist(db_session, rocan)

    report = script.run(db_session, script.build_plan(), rocan.username, dry_run=True, replace=True)

    view = items(db_session)
    assert (report.disabled, report.categories_filled) == (2, 4)
    assert [item["display_code"] for item in view["items"]] == ["U.F.1", "U.S.1"]
    assert all(item["enabled"] for item in view["items"])


# --- kode ganda dan --reset -----------------------------------------------------------------

def old_script_checklist(db, rocan):
    """Seperti VPS yang diisi skrip versi lama: bagian I dan III sebagai item buatan ROCAN."""
    def rocan_copy(item):
        return {"item_id": str(uuid4()), "display_code": item["display_code"], "section": item["section"],
                "inspection_type": item["inspection_type"], "method": "llm", "executor": "app",
                "applies_to": item["applies_to"], "criterion": item["criterion"], "builtin": False, "enabled": True}
    copies = [rocan_copy(item) for item in script.BUILTIN_ITEMS if item["display_code"].startswith(("I.", "III."))]
    version = ChecklistVersion(nama_versi="Checklist lama", is_active=True, created_by=rocan.id,
                               screening_1_items=copies, screening_2_items=[])
    db.execute(ChecklistVersion.__table__.update().values(is_active=False))
    db.add(version)
    db.commit()
    return version


def test_a_checklist_filled_by_the_old_script_is_refused_without_changing_anything(db_session, rocan):
    old_script_checklist(db_session, rocan)
    builtin_before = db_session.query(ChecklistBuiltinItem).count()

    with pytest.raises(script.ImportFailed, match=r"I\.A\.1.*--reset"):
        script.run(db_session, script.build_plan(), rocan.username, replace=True)

    db_session.expire_all()
    assert db_session.query(ChecklistBuiltinItem).count() == builtin_before
    view = items(db_session)
    assert all(not item["builtin"] for item in view["items"])  # tidak ada salinan bawaan yang ditambahkan


def test_an_ai_item_code_used_for_another_question_is_refused(db_session, rocan):
    version = ChecklistVersion(nama_versi="Lain", is_active=True, created_by=rocan.id, screening_2_items=[],
                               screening_1_items=[{"item_id": str(uuid4()), "display_code": "II.A.1", "section": "Uji",
                                                   "inspection_type": "substance", "method": "llm", "executor": "app",
                                                   "applies_to": "tor", "criterion": "Pertanyaan lain", "builtin": False,
                                                   "enabled": True}])
    db_session.execute(ChecklistVersion.__table__.update().values(is_active=False))
    db_session.add(version)
    db_session.commit()

    with pytest.raises(script.ImportFailed, match=r"II\.A\.1"):
        script.run(db_session, script.build_plan(), rocan.username)


class FakeStorage:
    def __init__(self):
        self.deleted = []

    def delete_file(self, key):
        self.deleted.append(key)


def reviewed_requests(db):
    """Pengajuan yang pernah direview, versi perbaikannya, dan satu yang tertahan "Menunggu reviu" tanpa run."""
    rocan, satker, request, hasil = build_chain(db)
    def copy_of(**changes):
        fields = {name: getattr(request, name) for name in (
            "satker_id", "master_ro_row_id", "fiscal_year", "title", "description", "proposal_category",
            "hierarchy_snapshot", "tor_sha256", "tor_filename", "tor_size_bytes", "rab_sha256", "rab_filename",
            "rab_size_bytes")}
        return ReviewRequest(**{**fields, **changes})
    child = copy_of(title="Perbaikan", status=ReviewRequestStatus.MENUNGGU_REVIEW, version_number=2,
                    parent_request_id=request.id, tor_storage_key="tor_rab/t2.pdf", rab_storage_key="tor_rab/r2.pdf")
    waiting = copy_of(title="Belum direview", status=ReviewRequestStatus.MENUNGGU_REVIEW,
                      tor_storage_key="tor_rab/t3.pdf", rab_storage_key="tor_rab/r3.pdf")
    db.add_all([child, waiting])
    db.commit()
    return request, child, waiting


def test_reset_deletes_every_request_and_checklist_then_fills_a_clean_one(db_session, rocan, monkeypatch):
    storage = FakeStorage()
    monkeypatch.setattr(script, "get_file_storage_service", lambda: storage)
    old_script_checklist(db_session, rocan)
    reviewed, child, waiting = reviewed_requests(db_session)
    db_session.add(ChecklistBuiltinItem(display_code="T1.9", section="Tim 1", inspection_type="format_completeness",
                                        method="rule", applies_to="tor", criterion="Sisa uji", position=99))
    db_session.commit()
    request_ids = [reviewed.id, child.id, waiting.id]

    removed = script.reset(db_session)
    script.run(db_session, script.build_plan(), rocan.username)

    assert removed.versions == 2 and len(removed.requests) == 3
    assert sorted(storage.deleted) == [f"tor_rab/{kind}{n}.pdf" for kind in "rt" for n in ("", "2", "3")]
    db_session.expire_all()
    # Semua pengajuan, termasuk yang tertahan "Menunggu reviu" tanpa run.
    assert [db_session.get(ReviewRequest, request_id) for request_id in request_ids] == [None, None, None]
    assert db_session.query(ReviewRequest).count() == 0
    assert db_session.query(ChecklistVersion).count() == 1
    assert {row.display_code for row in db_session.query(ChecklistBuiltinItem)} == set(BUILTIN_CODES)
    view = items(db_session)
    codes = [item["display_code"] for item in view["items"]]
    assert codes == sorted([item["display_code"] for item in script.AI_ITEMS] + BUILTIN_CODES, key=code_key)
    assert len(codes) == len(set(codes)) and view["is_active"] is True


def test_reset_dry_run_only_lists_what_would_go(db_session, rocan, monkeypatch):
    storage = FakeStorage()
    monkeypatch.setattr(script, "get_file_storage_service", lambda: storage)
    old_script_checklist(db_session, rocan)
    reviewed, _, _ = reviewed_requests(db_session)

    removed = script.reset(db_session, dry_run=True)

    assert removed.versions == 2 and len(removed.requests) == 3 and len(removed.files) == 6
    assert str(reviewed.id) in removed.requests[0]
    db_session.expire_all()
    assert db_session.query(ChecklistVersion).count() == 2 and storage.deleted == []
    assert db_session.query(ReviewRequest).count() == 3


def test_reset_without_konfirmasi_is_refused_before_touching_the_database(capsys, monkeypatch):
    def no_database():
        raise AssertionError("database dibuka tanpa --konfirmasi")
    monkeypatch.setattr(script, "SessionLocal", no_database)

    assert script.main(["--reset"]) == 2
    assert "--konfirmasi" in capsys.readouterr().err


def test_reset_checks_the_rocan_account_before_deleting_anything(db_session, rocan, monkeypatch, capsys):
    db_session.add(User(username=f"R{uuid4().hex[:12]}", hashed_password="x", role=UserRole.ROCAN))
    old_script_checklist(db_session, rocan)
    reviewed_requests(db_session)

    class Session:
        def __getattr__(self, name):
            return getattr(db_session, name)

        def close(self):
            pass
    monkeypatch.setattr(script, "SessionLocal", Session)

    assert script.main(["--reset", "--konfirmasi"]) == 1  # dua ROCAN aktif, tanpa --username

    assert "--username" in capsys.readouterr().err
    db_session.expire_all()
    assert db_session.query(ChecklistVersion).count() == 2
    assert db_session.query(ReviewRequest).count() == 3


# --- hanya kategori ------------------------------------------------------------------

def test_categories_only_replaces_the_category_texts_and_leaves_the_checklist_alone(db_session, rocan):
    legacy_checklist(db_session, rocan)
    fill(db_session, "K1", traits=["Ciri lama"])
    before, count = items(db_session), versions(db_session)

    report = script.run_categories(db_session, script.build_plan())

    assert categories(db_session)["K1"].traits == script.CATEGORY_TRAITS["K1"]
    assert items(db_session) == before and versions(db_session) == count  # checklist tidak disentuh
    assert report.categories_filled >= 1
    again = script.run_categories(db_session, script.build_plan())
    assert (again.categories_filled, again.categories_skipped) == (0, 4)


def test_the_category_traits_in_the_script_are_the_training_lines_of_llm_config():
    from app.services.review import llm_config

    for code, category in llm_config.S2_CATEGORIES.items():
        assert (script.CATEGORY_TRAITS[code], script.CATEGORY_EXAMPLES[code]) == ([category["trait"]], category["example"])