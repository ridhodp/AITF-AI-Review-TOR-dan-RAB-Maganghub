"""Setiap migration bisa dibatalkan lalu dijalankan ulang (downgrade → upgrade).

Dijalankan di database test bersama; test selalu mengembalikan skema ke
``head`` di akhir agar test lain tidak terpengaruh.
"""
import json
import pytest
from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text

from app.core.config import settings
from tests.integration.conftest import _alembic_config

pytestmark = pytest.mark.integration


@pytest.fixture
def alembic_on_test_db(pg_engine, monkeypatch):
    # env.py membaca settings.DATABASE_URL; arahkan ke database test.
    monkeypatch.setattr(settings, "DATABASE_URL", pg_engine.url.render_as_string(hide_password=False))
    cfg = _alembic_config()
    yield cfg
    command.upgrade(cfg, "head")


def _tables(engine):
    engine.dispose()  # hindari cache metadata koneksi lama
    return set(inspect(engine).get_table_names())


def test_head_has_no_notifications_table(pg_engine):
    assert "notifications" not in _tables(pg_engine)


def test_downgrade_0002_restores_notifications_then_upgrade_drops_it(pg_engine, alembic_on_test_db):
    command.downgrade(alembic_on_test_db, "0001_initial_schema_v2")
    restored = inspect(pg_engine)
    assert "notifications" in restored.get_table_names()
    assert {ix["name"] for ix in restored.get_indexes("notifications")} == {
        "ix_notifications_user_id", "ix_notifications_related_review_id",
    }

    command.upgrade(alembic_on_test_db, "head")
    assert "notifications" not in _tables(pg_engine)


def test_migration_history_is_a_single_line(alembic_on_test_db):
    # Dua migration dengan down_revision yang sama membuat dua "head" dan upgrade gagal.
    heads = ScriptDirectory.from_config(alembic_on_test_db).get_heads()
    assert len(heads) == 1


# --- 0003: Master RO satu tabel ---------------------------------------------------

def _insert_dataset_era_rows(conn):
    """Isi skema 0002 (dataset + baris) untuk menguji pemindahan data ke 0003."""
    from uuid import uuid4

    user = uuid4()
    conn.execute(text("INSERT INTO users (id, nip, nama, hashed_password, role) VALUES (:id, :nip, 'Importir', 'x', 'rocan')"),
                 {"id": user, "nip": f"M{user.hex[:12]}"})
    ids = {}
    for name, year, status in [("aktif26", 2026, "active"), ("lama26", 2026, "superseded"),
                               ("draf26", 2026, "draft"), ("draf27", 2027, "draft")]:
        ids[name] = uuid4()
        conn.execute(text(
            "INSERT INTO master_ro_datasets (id, fiscal_year, source_filename, source_sha256, status, imported_by) "
            "VALUES (:id, :y, 'f.csv', :sha, CAST(:s AS dataset_status_enum), :u)"),
            {"id": ids[name], "y": year, "sha": "0" * 64, "s": status, "u": user})
    rows = {}
    for key, dataset, ro, issue in [("normal", "aktif26", "001", False), ("issue", "aktif26", "002", True),
                                    ("lama", "lama26", "001", False), ("draf_tahun_aktif", "draf26", "001", False),
                                    ("draf_tahun_baru", "draf27", "001", False)]:
        rows[key] = uuid4()
        conn.execute(text(
            "INSERT INTO master_ro_rows (id, dataset_id, row_number, program_code, program_name, activity_code, activity_name, "
            "kro_code, kro_name, ro_code, ro_name, unit_eselon1_code, unit_eselon1_name, unit_eselon2_code, unit_eselon2_name, "
            "priority, raw, has_issue) VALUES (:id, :d, 1, 'P', 'P', 'A', 'A', 'K', 'K', :ro, 'R', 'E1', 'E1', 'E2', 'E2', "
            "'Prioritas Nasional', '{}', :issue)"),
            {"id": rows[key], "d": ids[dataset], "ro": ro, "issue": issue})
    return rows


def test_upgrade_0003_moves_rows_into_single_table(pg_engine, alembic_on_test_db):
    command.downgrade(alembic_on_test_db, "0002_drop_notifications")
    with pg_engine.begin() as conn:
        rows = _insert_dataset_era_rows(conn)

    command.upgrade(alembic_on_test_db, "head")

    with pg_engine.connect() as conn:
        result = {r.id: (r.fiscal_year, r.is_active) for r in conn.execute(text("SELECT id, fiscal_year, is_active FROM master_ro_rows"))}
    assert result[rows["normal"]] == (2026, True)
    assert result[rows["issue"]] == (2026, False)            # ber-issue → tersembunyi
    assert result[rows["draf_tahun_baru"]] == (2027, False)  # draf tahun tanpa data aktif dipertahankan
    assert rows["lama"] not in result                        # salinan superseded dibuang
    assert rows["draf_tahun_aktif"] not in result            # draf yang kembar dengan data aktif dibuang
    assert {"master_ro_datasets", "master_ro_issues"}.isdisjoint(_tables(pg_engine))
    with pg_engine.begin() as conn:
        conn.execute(text("DELETE FROM master_ro_rows"))
        conn.execute(text("DELETE FROM users WHERE username LIKE 'M%' AND role = 'rocan'"))
        conn.execute(text("DELETE FROM unit_eselon2"))  # 0008 mengisi daftar unit dari baris di atas
        conn.execute(text("DELETE FROM unit_eselon1"))


def test_downgrade_0003_restores_dataset_tables(pg_engine, alembic_on_test_db):
    command.downgrade(alembic_on_test_db, "0002_drop_notifications")
    assert {"master_ro_datasets", "master_ro_issues"} <= _tables(pg_engine)

    command.upgrade(alembic_on_test_db, "head")
    assert {"master_ro_datasets", "master_ro_issues"}.isdisjoint(_tables(pg_engine))



# --- 0004: username menggantikan NIP ------------------------------------------------

def test_upgrade_0004_turns_existing_nip_into_username(pg_engine, alembic_on_test_db):
    from uuid import uuid4

    command.downgrade(alembic_on_test_db, "0003_master_ro_single_table")
    user_id = uuid4()
    with pg_engine.begin() as conn:
        conn.execute(text("INSERT INTO users (id, nip, nama, hashed_password, role) "
                          "VALUES (:id, '199001012020011001', 'Admin', 'x', 'super_admin')"), {"id": user_id})

    command.upgrade(alembic_on_test_db, "head")

    with pg_engine.begin() as conn:
        assert conn.execute(text("SELECT username FROM users WHERE id = :id"), {"id": user_id}).scalar_one() == "199001012020011001"
        conn.execute(text("DELETE FROM users WHERE id = :id"), {"id": user_id})


def test_downgrade_0004_restores_nip_column(pg_engine, alembic_on_test_db):
    command.downgrade(alembic_on_test_db, "0003_master_ro_single_table")
    engine_columns = {c["name"] for c in inspect(pg_engine).get_columns("users")}
    assert "nip" in engine_columns and "username" not in engine_columns

    command.upgrade(alembic_on_test_db, "head")
    assert "username" in {c["name"] for c in inspect(pg_engine).get_columns("users")}


# --- 0008: daftar unit kerja; akun tanpa nama dan email ------------------------------

def _row(conn, ro, e1, e1_name, e2, e2_name):
    from uuid import uuid4
    conn.execute(text(
        "INSERT INTO master_ro_rows (id, fiscal_year, program_code, program_name, activity_code, activity_name, "
        "kro_code, kro_name, ro_code, ro_name, unit_eselon1_code, unit_eselon1_name, unit_eselon2_code, unit_eselon2_name, "
        "priority) VALUES (:id, 2026, 'P', 'P', 'A', 'A', 'K', 'K', :ro, 'R', :e1, :n1, :e2, :n2, 'Prioritas Nasional')"),
        {"id": uuid4(), "ro": ro, "e1": e1, "n1": e1_name, "e2": e2, "n2": e2_name})


def test_upgrade_0008_fills_the_unit_list_and_drops_name_and_email(pg_engine, alembic_on_test_db):
    from uuid import uuid4
    command.downgrade(alembic_on_test_db, "0007_categories")
    satker = uuid4()
    with pg_engine.begin() as conn:
        _row(conn, "001", "01", "Setjen B", "12", "Dewan Pers B")
        _row(conn, "002", "01", "Setjen A", "12", "Dewan Pers A")   # nama berbeda untuk kode yang sama
        _row(conn, "003", "11", "Ekodig", "12", "Pos dan Penyiaran")  # kode Eselon II sama, unit kerja lain
        conn.execute(text(
            "INSERT INTO users (id, username, nama, email, hashed_password, role, unit_eselon1_code, unit_eselon1_name, "
            "unit_eselon2_code, unit_eselon2_name) VALUES (:id, 'satkerlama', 'Satker', 'a@b.id', 'x', 'satker', "
            "'01', 'Setjen B', '30', 'Biro Lama')"), {"id": satker})  # pasangan yang tidak ada di Master RO

    command.upgrade(alembic_on_test_db, "head")

    with pg_engine.begin() as conn:
        units = set(conn.execute(text(
            "SELECT u1.code, u1.name, u2.code, u2.name FROM unit_eselon2 u2 JOIN unit_eselon1 u1 ON u1.id = u2.eselon1_id")))
        rows = set(conn.execute(text("SELECT unit_eselon1_name, unit_eselon2_name FROM master_ro_rows WHERE unit_eselon1_code = '01'")))
        user = conn.execute(text("SELECT unit_eselon1_name FROM users WHERE id = :id"), {"id": satker}).scalar_one()
        conn.execute(text("DELETE FROM master_ro_rows"))
        conn.execute(text("DELETE FROM users WHERE id = :id"), {"id": satker})
        conn.execute(text("DELETE FROM unit_eselon2"))
        conn.execute(text("DELETE FROM unit_eselon1"))
    assert units == {
        ("01", "Setjen A", "12", "Dewan Pers A"), ("01", "Setjen A", "30", "Biro Lama"),
        ("11", "Ekodig", "12", "Pos dan Penyiaran"),
    }
    assert rows == {("Setjen A", "Dewan Pers A")}  # salinan diseragamkan dengan daftar
    assert user == "Setjen A"
    assert {"nama", "email"}.isdisjoint(c["name"] for c in inspect(pg_engine).get_columns("users"))


def test_downgrade_0008_restores_name_from_username(pg_engine, alembic_on_test_db):
    from uuid import uuid4
    user_id = uuid4()
    with pg_engine.begin() as conn:
        conn.execute(text("INSERT INTO users (id, username, hashed_password, role) VALUES (:id, 'rocanlama', 'x', 'rocan')"),
                     {"id": user_id})

    command.downgrade(alembic_on_test_db, "0007_categories")

    assert {"unit_eselon1", "unit_eselon2"}.isdisjoint(_tables(pg_engine))
    with pg_engine.begin() as conn:
        assert conn.execute(text("SELECT nama FROM users WHERE id = :id"), {"id": user_id}).scalar_one() == "rocanlama"
    command.upgrade(alembic_on_test_db, "head")
    with pg_engine.begin() as conn:
        conn.execute(text("DELETE FROM users WHERE id = :id"), {"id": user_id})


# --- 0018: urutan kategori dan nomor+nama kategori per pengajuan ---------------------

def test_upgrade_0018_keeps_the_current_order_and_freezes_it_in_existing_requests(pg_engine, alembic_on_test_db):
    from uuid import uuid4
    command.downgrade(alembic_on_test_db, "0017_review_request_drafts")
    satker, row, request = uuid4(), uuid4(), uuid4()
    with pg_engine.begin() as conn:
        conn.execute(text("INSERT INTO categories (code, name, is_fallback) VALUES ('K5', 'RO Layanan Lain', false)"))
        conn.execute(text("INSERT INTO users (id, username, hashed_password, role) VALUES (:id, :u, 'x', 'satker')"),
                     {"id": satker, "u": f"s{uuid4().hex[:10]}"})
        conn.execute(text(
            "INSERT INTO master_ro_rows (id, fiscal_year, is_active, program_code, program_name, activity_code, activity_name, "
            "kro_code, kro_name, ro_code, ro_name, unit_eselon1_code, unit_eselon1_name, unit_eselon2_code, unit_eselon2_name) "
            "VALUES (:id, 2026, true, 'P', 'P', 'A', 'A', 'K', 'K', 'R18', 'R', 'E1', 'E1', 'E2', 'E2')"), {"id": row})
        conn.execute(text(
            "INSERT INTO review_requests (id, satker_id, master_ro_row_id, fiscal_year, title, description, proposal_category, "
            "hierarchy_snapshot, tor_storage_key, tor_sha256, tor_filename, tor_size_bytes, rab_storage_key, rab_sha256, "
            "rab_filename, rab_size_bytes) VALUES (:id, :satker, :row, 2026, 'T', 'd', 'K5', '{}', 't', 'a', 't.pdf', 1, "
            "'r', 'b', 'r.pdf', 1)"), {"id": request, "satker": satker, "row": row})

    command.upgrade(alembic_on_test_db, "head")

    with pg_engine.begin() as conn:
        positions = conn.execute(text("SELECT code, position FROM categories ORDER BY position")).all()
        snapshot = conn.execute(text("SELECT category_snapshot FROM review_requests WHERE id = :id"), {"id": request}).scalar_one()
        conn.execute(text("DELETE FROM review_requests WHERE id = :id"), {"id": request})
        conn.execute(text("DELETE FROM master_ro_rows WHERE id = :id"), {"id": row})
        conn.execute(text("DELETE FROM users WHERE id = :id"), {"id": satker})
        conn.execute(text("DELETE FROM categories WHERE code = 'K5'"))
    assert [tuple(p) for p in positions] == [("K1", 1), ("K2", 2), ("K3", 3), ("K5", 4), ("K4", 5)]
    assert snapshot["K5"] == {"display_code": "K4", "name": "RO Layanan Lain"}
    assert snapshot["K4"] == {"display_code": "K5", "name": "RO Non-Strategis"}


# --- 0019: ciri dan contoh RO menggantikan kriteria, pertanyaan, dan bagian TOR kategori ---------

def test_upgrade_0019_splits_old_criteria_into_traits_and_the_downgrade_turns_them_back_into_criteria(pg_engine, alembic_on_test_db):
    import json
    command.downgrade(alembic_on_test_db, "0018_category_order")
    criteria = [{"question": "pemeliharaan rutin / layanan inti PNBP", "detail": "seperti PDN", "reference": "PKPN"},
                {"question": "penugasan Perpres", "detail": " ", "reference": None}]
    with pg_engine.begin() as conn:
        conn.execute(text("UPDATE categories SET criteria = CAST(:c AS jsonb), question = 'Apakah wajib?', "
                          "tor_sections = '[\"dasar_hukum\"]' WHERE code = 'K1'"), {"c": json.dumps(criteria)})
        conn.execute(text("UPDATE categories SET criteria = CAST(:c AS jsonb) WHERE code = 'K4'"),
                     {"c": json.dumps([{"question": "Tidak terkait", "detail": "seremonial"}])})

    command.upgrade(alembic_on_test_db, "0019_category_traits")  # 0021 sesudahnya mengganti isi K1-K4
    with pg_engine.begin() as conn:
        rows = {row.code: row for row in conn.execute(text("SELECT code, traits, example FROM categories")).all()}
        columns = {row[0] for row in conn.execute(text(
            "SELECT column_name FROM information_schema.columns WHERE table_name = 'categories'")).all()}
    command.downgrade(alembic_on_test_db, "0018_category_order")
    with pg_engine.begin() as conn:
        restored = conn.execute(text("SELECT criteria, question, tor_sections FROM categories WHERE code = 'K1'")).one()
        conn.execute(text("UPDATE categories SET criteria = '[]', question = '', tor_sections = '[]'"))
    command.upgrade(alembic_on_test_db, "head")

    assert (rows["K1"].traits, rows["K1"].example) == (["pemeliharaan rutin", "layanan inti PNBP", "penugasan Perpres"], "seperti PDN")
    assert (rows["K4"].traits, rows["K4"].example) == ([], "")  # kategori cadangan tidak diperiksa AI
    assert {"criteria", "question", "tor_sections"}.isdisjoint(columns) and {"traits", "example"} <= columns
    assert tuple(restored) == ([{"question": "pemeliharaan rutin", "detail": "seperti PDN", "reference": None},
                                {"question": "layanan inti PNBP", "detail": None, "reference": None},
                                {"question": "penugasan Perpres", "detail": None, "reference": None}], "", [])


# --- 0021: ciri dan contoh K1-K4 dari llm_config.json (EXP05) --------------------------------------------------------

def test_upgrade_0021_fills_the_training_texts_but_not_a_renamed_category(pg_engine, alembic_on_test_db):
    from app.services.review import llm_config

    command.downgrade(alembic_on_test_db, "0020_reference_table_extraction")
    with pg_engine.begin() as conn:
        conn.execute(text("UPDATE categories SET traits = '[\"ciri lama\"]', example = 'contoh lama'"))
        conn.execute(text("UPDATE categories SET name = 'RO Unggulan' WHERE code = 'K2'"))
    command.upgrade(alembic_on_test_db, "head")
    with pg_engine.begin() as conn:
        rows = {row.code: row for row in conn.execute(text("SELECT code, traits, example FROM categories")).all()}
        conn.execute(text("UPDATE categories SET name = 'RO Prioritas Strategis' WHERE code = 'K2'"))
        conn.execute(text("UPDATE categories SET traits = CAST(:t AS jsonb), example = :e WHERE code = 'K2'"),
                     {"t": json.dumps([llm_config.S2_CATEGORIES["K2"]["trait"]]), "e": llm_config.S2_CATEGORIES["K2"]["example"]})

    for code in ("K1", "K3", "K4"):
        expected = llm_config.S2_CATEGORIES[code]
        assert (rows[code].traits, rows[code].example) == ([expected["trait"]], expected["example"])
    assert (rows["K2"].traits, rows["K2"].example) == (["ciri lama"], "contoh lama")  # sudah diganti nama: tidak disentuh
