"""Kelola Master RO oleh ROCAN ke PostgreSQL sungguhan (kontrak §3.3.3)."""
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.rbac import get_current_user
from app.main import app
from app.models.master_ro import MasterRORow
from app.models.unit import UnitEselon1, UnitEselon2
from app.models.user import User, UserRole
from tests.integration.test_results_flow import build_chain
from tests.paths import API

pytestmark = pytest.mark.integration

URL = f"{API}/master-data"


def units(*pairs):
    return [{"unit_eselon1_code": e1, "unit_eselon2_code": e2} for e1, e2 in pairs]


def body(ro="001", year=2027, unit_pairs=(("01", "12"),), **overrides):
    """Isi tambah baris: satu RO untuk satu satuan kerja atau lebih."""
    data = {
        "fiscal_year": year,
        "program": {"code": "059.GH", "name": " Program Komunikasi Publik dan Media "},
        "activity": {"code": "4511", "name": "Kegiatan"},
        "kro": {"code": "PBM", "name": "KRO"},
        "ro": ro if isinstance(ro, dict) else {"code": ro, "name": "RO"},
        "units": units(*unit_pairs),
    }
    data.update(overrides)
    return data


def single(ro="001", year=2027, unit=("01", "12"), **overrides):
    """Isi ubah baris: satu RO untuk satu satuan kerja."""
    data = body(ro, year, **overrides)
    return {**{k: v for k, v in data.items() if k != "units"}, **units(unit)[0]}


@pytest.fixture
def client(db_session):
    rocan = User(username=f"R{uuid4().hex[:12]}", hashed_password="x", role=UserRole.ROCAN)
    setjen, ekodig = UnitEselon1(code="01", name="Sekretariat Jenderal"), UnitEselon1(code="11", name="Ditjen")
    db_session.add_all([
        rocan, setjen, ekodig,
        UnitEselon2(eselon1=setjen, code="12", name="Sekretariat Dewan Pers"),
        UnitEselon2(eselon1=ekodig, code="12", name="Direktorat Pos dan Penyiaran"),
    ])
    db_session.commit()
    state = {"user": rocan}
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_current_user] = lambda: state["user"]
    http = TestClient(app)

    def as_(role=None, unit=None):
        state["user"] = rocan if role is None else SimpleNamespace(
            id=uuid4(), role=role, unit_eselon1_code=unit and unit[0], unit_eselon2_code=unit and unit[1])
        return http

    try:
        yield as_
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_user, None)


def test_new_row_is_hidden_until_activated(client):
    created = client().post(f"{URL}/rows", json=body())
    assert created.status_code == 201, created.text
    row = created.json()[0]
    assert row["is_active"] is False and row["in_use"] is False
    assert row["program"] == {"code": "059.GH", "name": "Program Komunikasi Publik dan Media"}  # dipangkas

    satker = client(UserRole.SATKER, ("01", "12"))
    assert satker.get(f"{URL}/programs", params={"fiscal_year": 2027}).status_code == 404

    assert client().post(f"{URL}/rows/{row['id']}/activate").json()["is_active"] is True
    assert [p["code"] for p in client(UserRole.SATKER, ("01", "12")).get(f"{URL}/programs", params={"fiscal_year": 2027}).json()] == ["059.GH"]


def test_activate_fiscal_year_publishes_all_hidden_rows(client):
    for ro in ("001", "002", "003"):
        client().post(f"{URL}/rows", json=body(ro))
    client().post(f"{URL}/rows", json=body("001", year=2028))

    response = client().post(f"{URL}/fiscal-years/2027/activate")

    assert response.json() == {"fiscal_year": 2027, "activated": 3, "active_row_count": 3}
    years = client().get(f"{URL}/fiscal-years").json()
    assert [(item["fiscal_year"], item["active_row_count"]) for item in years] == [(2027, 3)]  # 2028 belum diterbitkan


def test_rocan_can_list_years_whose_rows_are_all_still_hidden(client):
    for ro in ("001", "002"):
        client().post(f"{URL}/rows", json=body(ro))
    client().post(f"{URL}/rows", json=body("001", year=2028))
    client().post(f"{URL}/fiscal-years/2027/activate")

    rocan = client().get(f"{URL}/fiscal-years", params={"include_hidden": True}).json()
    satker = client(UserRole.SATKER, ("01", "12")).get(f"{URL}/fiscal-years", params={"include_hidden": True}).json()

    assert rocan == [{"fiscal_year": 2028, "active_row_count": 0, "row_count": 1},
                     {"fiscal_year": 2027, "active_row_count": 2, "row_count": 2}]
    assert [item["fiscal_year"] for item in satker] == [2027]  # Satker hanya tahun yang bisa diajukan


@pytest.mark.parametrize("q, expected", [
    ("pengaduan", ["002"]),          # nama RO, sebagian kata
    ("LAYANAN", ["001", "002"]),     # tanpa membedakan huruf besar/kecil
    ("PBM", ["001", "002"]),         # kode KRO
    ("pos dan", ["001"]),            # nama unit Eselon II
    ("%", []),                       # dibaca apa adanya, bukan pola
])
def test_rows_can_be_searched_by_code_or_name(client, q, expected):
    informasi, pengaduan = body("001", unit_pairs=(("11", "12"),)), body("002")
    informasi["ro"]["name"], pengaduan["ro"]["name"] = "Layanan Informasi", "Layanan Pengaduan"
    for row in (informasi, pengaduan):
        assert client().post(f"{URL}/rows", json=row).status_code == 201

    rows = client().get(f"{URL}/rows", params={"q": q}).json()

    assert sorted(row["ro"]["code"] for row in rows) == expected


def test_all_rows_of_a_year_can_be_switched_on_and_off_at_once(client):
    for ro in ("001", "002", "003"):
        client().post(f"{URL}/rows", json=body(ro))
    client().post(f"{URL}/rows", json=body("001", year=2028))

    on = client().post(f"{URL}/rows/bulk-active", json={"active": True, "fiscal_year": 2027})
    again = client().post(f"{URL}/rows/bulk-active", json={"active": True, "fiscal_year": 2027})
    off = client().post(f"{URL}/rows/bulk-active", json={"active": False, "fiscal_year": 2027})

    assert on.json() == {"active": True, "fiscal_year": 2027, "changed": 3, "active_row_count": 3, "total_row_count": 3}
    assert again.json()["changed"] == 0  # yang sudah aktif tidak dihitung
    assert off.json() == {"active": False, "fiscal_year": 2027, "changed": 3, "active_row_count": 0, "total_row_count": 3}
    assert client().get(f"{URL}/fiscal-years").json() == []  # tahun tanpa baris aktif tidak ditawarkan


def test_without_a_year_the_switch_applies_to_every_year_and_a_year_leaves_the_others_alone(client):
    client().post(f"{URL}/rows", json=body("001", year=2027))
    client().post(f"{URL}/rows", json=body("001", year=2028))

    only_2027 = client().post(f"{URL}/rows/bulk-active", json={"active": True, "fiscal_year": 2027}).json()
    everything = client().post(f"{URL}/rows/bulk-active", json={"active": True}).json()

    assert (only_2027["changed"], only_2027["active_row_count"], only_2027["total_row_count"]) == (1, 1, 1)
    assert everything == {"active": True, "fiscal_year": None, "changed": 1, "active_row_count": 2, "total_row_count": 2}


def test_switching_all_off_hides_rows_instead_of_deleting_them(client):
    client().post(f"{URL}/rows", json=body("001"))
    client().post(f"{URL}/rows/bulk-active", json={"active": True})

    off = client().post(f"{URL}/rows/bulk-active", json={"active": False})

    assert off.json()["changed"] == 1
    assert [row["is_active"] for row in client().get(f"{URL}/rows").json()] == [False]  # disembunyikan, tidak dihapus


@pytest.mark.parametrize("payload", [{}, {"active": "ya"}, {"active": True, "fiscal_year": 1999}, {"active": True, "x": 1}])
def test_bulk_switch_validates_its_input(client, payload):
    assert client().post(f"{URL}/rows/bulk-active", json=payload).status_code == 422


def test_duplicate_combination_in_same_year_is_409_but_other_year_is_fine(client):
    assert client().post(f"{URL}/rows", json=body()).status_code == 201

    duplicate = client().post(f"{URL}/rows", json=body())
    other_year = client().post(f"{URL}/rows", json=body(year=2028))
    other_unit = client().post(f"{URL}/rows", json=body(unit_pairs=(("11", "12"),)))

    assert duplicate.status_code == 409
    assert "sudah ada" in duplicate.json()["detail"]
    assert other_year.status_code == 201
    assert other_unit.status_code == 201  # pasangan Eselon I + II berbeda


@pytest.mark.parametrize("change", [
    {"kro": {"code": "  ", "name": "KRO"}},
    {"fiscal_year": 1999},
    {"units": units(("01", ""))},
    {"units": []},
])
def test_invalid_input_is_422(client, change):
    assert client().post(f"{URL}/rows", json=body(**change)).status_code == 422


def test_unit_must_be_in_the_unit_list_and_names_come_from_it(client):
    created = client().post(f"{URL}/rows", json=body(unit_pairs=(("11", "12"),))).json()[0]
    missing = client().post(f"{URL}/rows", json=body(unit_pairs=(("01", "99"),)))

    assert (created["unit_eselon1"], created["unit_eselon2"]) == (
        {"code": "11", "name": "Ditjen"}, {"code": "12", "name": "Direktorat Pos dan Penyiaran"})
    assert missing.status_code == 422
    assert missing.json()["detail"] == "Unit Eselon I 01 / Eselon II 99 tidak ditemukan di daftar satuan kerja"


def test_one_ro_can_be_created_for_several_satker_at_once(client):
    created = client().post(f"{URL}/rows", json=body(unit_pairs=(("01", "12"), ("11", "12"))))

    assert created.status_code == 201, created.text
    rows = created.json()
    assert [(r["unit_eselon1"]["code"], r["unit_eselon2"]["name"]) for r in rows] == [
        ("01", "Sekretariat Dewan Pers"), ("11", "Direktorat Pos dan Penyiaran")]
    assert {r["ro"]["code"] for r in rows} == {"001"} and len({r["id"] for r in rows}) == 2
    assert len(client().get(f"{URL}/rows", params={"fiscal_year": 2027}).json()) == 2


@pytest.mark.parametrize("pairs, status", [
    ((("01", "12"), ("01", "99")), 422),  # satker kedua tidak ada
    ((("01", "12"), ("01", "12")), 409),  # satker sama dua kali
])
def test_creating_for_several_satker_is_all_or_nothing(client, pairs, status):
    response = client().post(f"{URL}/rows", json=body(unit_pairs=pairs))

    assert response.status_code == status
    assert client().get(f"{URL}/rows").json() == []


def test_update_and_delete_unused_row(client):
    row_id = client().post(f"{URL}/rows", json=body()).json()[0]["id"]

    changed = single(ro="009") | {"ro": {"code": "009", "name": "RO baru"}}
    updated = client().put(f"{URL}/rows/{row_id}", json=changed)
    assert updated.status_code == 200
    assert updated.json()["ro"] == {"code": "009", "name": "RO baru"}

    assert client().delete(f"{URL}/rows/{row_id}").status_code == 204
    assert client().put(f"{URL}/rows/{row_id}", json=single()).status_code == 404


def test_row_used_by_a_request_cannot_be_changed_or_deleted_only_deactivated(client, db_session):
    _, _, request, _ = build_chain(db_session)
    row_id = str(request.master_ro_row_id)

    assert client().get(f"{URL}/rows", params={"fiscal_year": 2027}).json()[0]["in_use"] is True
    changed = client().put(f"{URL}/rows/{row_id}", json=single())
    deleted = client().delete(f"{URL}/rows/{row_id}")
    deactivated = client().post(f"{URL}/rows/{row_id}/deactivate")

    assert changed.status_code == 409 and "nonaktifkan" in changed.json()["detail"]
    assert deleted.status_code == 409
    assert deactivated.status_code == 200 and deactivated.json()["is_active"] is False
    db_session.expire_all()
    assert db_session.get(MasterRORow, request.master_ro_row_id) is not None


def test_list_rows_includes_hidden_rows_and_paginates(client):
    for ro in ("001", "002", "003"):
        client().post(f"{URL}/rows", json=body(ro))

    page = client().get(f"{URL}/rows", params={"fiscal_year": 2027, "limit": 2})
    hidden_only = client().get(f"{URL}/rows", params={"fiscal_year": 2027, "is_active": False})

    assert page.headers["X-Total-Count"] == "3"
    assert [r["ro"]["code"] for r in page.json()] == ["001", "002"]
    assert len(hidden_only.json()) == 3


@pytest.mark.parametrize("role", [UserRole.SATKER, UserRole.SUPER_ADMIN])
def test_only_rocan_can_manage(client, role):
    other = client(role, ("01", "12"))

    assert other.get(f"{URL}/rows").status_code == 403
    assert other.post(f"{URL}/rows", json=body()).status_code == 403
    assert other.post(f"{URL}/fiscal-years/2027/activate").status_code == 403
    assert other.post(f"{URL}/rows/bulk-active", json={"active": False}).status_code == 403

def test_rows_show_who_added_them_and_stay_valid_without_an_author(client, db_session):
    row = client().post(f"{URL}/rows", json=body()).json()[0]

    author = db_session.get(User, UUID(row["created_by"]))
    assert row["created_by_username"] == author.username

    db_session.get(MasterRORow, UUID(row["id"])).created_by = None  # baris impor tidak punya pembuat
    db_session.commit()
    listed = client().get(f"{URL}/rows", params={"fiscal_year": 2027}).json()[0]
    assert listed["created_by"] is None and listed["created_by_username"] is None


# --- hierarki: Program → Kegiatan → KRO → RO -----------------------------------

def level(code, name):
    return {"code": code, "name": name}


@pytest.mark.parametrize("change, message", [
    ({"program": level("059.GH", "Nama lain")}, 'Program 059.GH sudah bernama "Program Komunikasi Publik dan Media"'),
    ({"program": level("060.AA", "Program lain")}, "Kegiatan 4511 sudah terdaftar di Program 059.GH pada tahun 2027, bukan Program 060.AA"),
    ({"activity": level("4511", "Kegiatan lain")}, 'Kegiatan 4511 sudah bernama "Kegiatan"'),
    ({"kro": level("PBM", "KRO lain")}, 'KRO PBM sudah bernama "KRO"'),
    ({"ro": level("001", "RO lain")}, 'RO 001 sudah bernama "RO"'),
])
def test_a_code_keeps_its_parent_and_its_name_within_a_year(client, change, message):
    assert client().post(f"{URL}/rows", json=body()).status_code == 201

    response = client().post(f"{URL}/rows", json=body(unit_pairs=(("11", "12"),), **change))

    assert response.status_code == 409 and message in response.json()["detail"]
    assert client().post(f"{URL}/rows", json=body(year=2028, **change)).status_code == 201  # tahun lain bebas


def test_kro_and_ro_codes_only_mean_something_inside_their_parent(client):
    assert client().post(f"{URL}/rows", json=body()).status_code == 201
    other = {"activity": level("4512", "Kegiatan dua"), "kro": level("PBM", "KRO di kegiatan dua"),
             "ro": level("001", "RO di kegiatan dua")}

    assert client().post(f"{URL}/rows", json=body(**other)).status_code == 201


def test_editing_a_row_may_keep_its_own_names_but_not_contradict_others(client):
    first = client().post(f"{URL}/rows", json=body()).json()[0]["id"]
    client().post(f"{URL}/rows", json=body(ro="002"))

    assert client().put(f"{URL}/rows/{first}", json=single(unit=("11", "12"))).status_code == 200
    renamed = client().put(f"{URL}/rows/{first}", json=single(kro=level("PBM", "KRO baru")))
    assert renamed.status_code == 409  # RO 002 masih memakai nama lama


def test_the_structure_tree_counts_rows_including_hidden_ones(client):
    client().post(f"{URL}/rows", json=body(unit_pairs=(("01", "12"), ("11", "12"))))
    client().post(f"{URL}/rows", json=body(ro="002"))
    client().post(f"{URL}/rows", json=body(kro=level("PBN", "KRO dua")))
    client().post(f"{URL}/rows", json=body(year=2028))

    tree = client().get(f"{URL}/structure", params={"fiscal_year": 2027}).json()

    assert [(p["code"], p["name"], p["row_count"]) for p in tree] == [("059.GH", "Program Komunikasi Publik dan Media", 4)]
    kros = tree[0]["children"][0]["children"]
    assert [(k["code"], k["row_count"]) for k in kros] == [("PBM", 3), ("PBN", 1)]
    assert [(r["code"], r["row_count"], r["children"]) for r in kros[0]["children"]] == [("001", 2, []), ("002", 1, [])]
    assert client(UserRole.SATKER, ("01", "12")).get(f"{URL}/structure", params={"fiscal_year": 2027}).status_code == 403


def change(level_name, path, code, name, year=2027):
    return {"fiscal_year": year, "level": level_name, "path": path, "code": code, "name": name}


def test_renaming_a_level_changes_every_row_below_it_in_that_year_only(client, db_session):
    client().post(f"{URL}/rows", json=body(unit_pairs=(("01", "12"), ("11", "12"))))
    client().post(f"{URL}/rows", json=body(ro="002"))
    client().post(f"{URL}/rows", json=body(activity=level("4512", "Kegiatan dua"), kro=level("PBM", "KRO"), ro=level("001", "RO")))
    client().post(f"{URL}/rows", json=body(year=2028))

    response = client().put(f"{URL}/structure", json=change("kro", ["059.GH", "4511", "PBM"], "PBX", "KRO baru"))

    assert response.status_code == 200 and response.json() == {"changed": 3}
    rows = client().get(f"{URL}/rows").json()
    assert sorted((r["fiscal_year"], r["activity"]["code"], r["kro"]["code"], r["kro"]["name"]) for r in rows) == [
        (2027, "4511", "PBX", "KRO baru"), (2027, "4511", "PBX", "KRO baru"), (2027, "4511", "PBX", "KRO baru"),
        (2027, "4512", "PBM", "KRO"),  # KRO PBM di Kegiatan lain tidak tersentuh
        (2028, "4511", "PBM", "KRO"),  # tahun lain tidak tersentuh
    ]


def test_a_level_used_by_a_request_can_still_be_renamed_and_the_request_keeps_its_copy(client, db_session):
    _, _, request, _ = build_chain(db_session)
    row = db_session.get(MasterRORow, request.master_ro_row_id)
    path, snapshot = [row.program_code, row.activity_code], dict(request.hierarchy_snapshot)

    response = client().put(f"{URL}/structure", json=change("activity", path, "9999", "Kegiatan baru", year=row.fiscal_year))

    assert response.status_code == 200 and response.json()["changed"] >= 1
    db_session.expire_all()
    assert (row.activity_code, row.activity_name) == ("9999", "Kegiatan baru")
    assert db_session.get(type(request), request.id).hierarchy_snapshot == snapshot


def test_renaming_to_a_code_that_already_exists_is_refused_not_merged(client):
    client().post(f"{URL}/rows", json=body())
    client().post(f"{URL}/rows", json=body(kro=level("PBN", "KRO dua")))
    client().post(f"{URL}/rows", json=body(activity=level("4512", "Kegiatan dua")))

    kro = client().put(f"{URL}/structure", json=change("kro", ["059.GH", "4511", "PBM"], "PBN", "KRO"))
    activity = client().put(f"{URL}/structure", json=change("activity", ["059.GH", "4511"], "4512", "Kegiatan"))
    name_only = client().put(f"{URL}/structure", json=change("program", ["059.GH"], "059.GH", "Nama baru"))

    assert kro.status_code == 409 and kro.json()["detail"] == "KRO PBN sudah ada pada tahun 2027"
    assert activity.status_code == 409 and activity.json()["detail"] == "Kegiatan 4512 sudah ada pada tahun 2027"
    assert name_only.status_code == 200 and name_only.json() == {"changed": 3}


@pytest.mark.parametrize("payload, status", [
    (change("ro", ["059.GH", "4511", "PBM"], "001", "RO"), 422),  # path tidak sampai RO
    (change("program", ["000"], "000", "Tidak ada"), 404),
    (change("program", ["059.GH"], " ", "Nama"), 422),
])
def test_structure_change_validates_its_input(client, payload, status):
    client().post(f"{URL}/rows", json=body())

    assert client().put(f"{URL}/structure", json=payload).status_code == status


def test_a_kegiatan_code_is_unique_across_programs_when_renamed(client):
    client().post(f"{URL}/rows", json=body())
    client().post(f"{URL}/rows", json=body(program=level("060.AA", "Program lain"), activity=level("6000", "Kegiatan lain")))

    moved = client().put(f"{URL}/structure", json=change("activity", ["060.AA", "6000"], "4511", "Kegiatan"))

    assert moved.status_code == 409 and moved.json()["detail"] == "Kegiatan 4511 sudah ada pada tahun 2027"


def test_the_only_row_of_an_ro_can_rename_it_through_row_edit(client):
    row_id = client().post(f"{URL}/rows", json=body()).json()[0]["id"]

    renamed = client().put(f"{URL}/rows/{row_id}", json=single(ro=level("001", "RO dengan nama baru")))

    assert renamed.status_code == 200 and renamed.json()["ro"]["name"] == "RO dengan nama baru"
