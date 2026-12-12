"""Unit tests for ORM constraints and enum correctness (PRD v2 schema)."""

from sqlalchemy.dialects import postgresql

from app.models import HasilReview, ReviewRequest, ReviewRequestStatus, User
from app.models.hasil_review import FinalCategory, FinalDecision


def test_username_is_unique_case_insensitively_and_format_checked():
    indexes = {index.name: index for index in User.__table__.indexes}
    username_index = indexes["uq_users_username_lower"]
    assert username_index.unique is True
    assert str(next(iter(username_index.expressions))) == "lower(username)"
    checks = {c.name: str(c.sqltext) for c in User.__table__.constraints if c.name == "ck_users_username_format"}
    assert checks == {"ck_users_username_format": "username ~ '^[A-Za-z0-9]{3,30}$'"}


def test_review_request_status_enum_contains_all_lifecycle_states():
    assert {status.value for status in ReviewRequestStatus} == {
        "menunggu_review",
        "dalam_proses",
        "siap_diverifikasi",
        "selesai_revisi",
        "selesai_disetujui",
        "gagal",
    }
    status_type = ReviewRequest.__table__.c.status.type
    # Label enum di PostgreSQL adalah VALUE (lihat migration 0001), bukan NAME.
    assert set(status_type.enums) == {status.value for status in ReviewRequestStatus}


def test_hasil_review_jsonb_round_trips_through_postgresql_processors():
    original = {
        "screening_1": [{"item_id": "S1-01", "status": "Sesuai"}],
        "screening_2": [{"item_id": "S2-01", "status": "Sesuai", "kategori": "K1"}],
    }
    jsonb_type = HasilReview.__table__.c.hasil_ai.type
    from sqlalchemy.dialects.postgresql.psycopg2 import PGDialect_psycopg2
    import json

    dialect = PGDialect_psycopg2()
    bind = jsonb_type.dialect_impl(dialect).bind_processor(dialect)
    result = jsonb_type.dialect_impl(dialect).result_processor(dialect, None)
    serialized_value = bind(original) if bind else json.dumps(original)
    restored = result(serialized_value) if result else json.loads(serialized_value)

    assert restored == original


def test_review_request_status_compiles_to_postgresql_enum():
    status_type = ReviewRequest.__table__.c.status.type
    dialect_type = status_type.dialect_impl(postgresql.dialect())
    assert isinstance(dialect_type, postgresql.ENUM)
    assert dialect_type.name == "review_request_status_enum"


def test_final_category_enum_values_are_k1_through_k4():
    assert {cat.value for cat in FinalCategory} == {"K1", "K2", "K3", "K4"}


def test_final_decision_enum_values():
    assert {d.value for d in FinalDecision} == {"selesai_revisi", "selesai_disetujui"}
