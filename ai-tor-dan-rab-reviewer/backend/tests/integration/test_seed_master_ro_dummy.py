"""Skrip seed Master RO contoh ke PostgreSQL sungguhan."""
import importlib.util
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.models.master_ro import MasterRORow

pytestmark = pytest.mark.integration

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "seed_master_ro_dummy.py"
_spec = importlib.util.spec_from_file_location("seed_master_ro_dummy", _SCRIPT)
script = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(script)


def count(db, **where):
    return db.scalar(select(func.count()).select_from(MasterRORow).filter_by(**where))


def test_seed_inserts_three_rows_and_is_idempotent(db_session):
    assert script.seed(db_session, 2031, active=True) == (3, 0)
    assert script.seed(db_session, 2031, active=True) == (0, 3)

    assert count(db_session, fiscal_year=2031, is_active=True) == 3
    pairs = set(db_session.execute(
        select(MasterRORow.unit_eselon1_code, MasterRORow.unit_eselon2_code).where(MasterRORow.fiscal_year == 2031)
    ).all())
    assert pairs == {("01", "12"), ("11", "12")}  # kode Eselon II sama, unit berbeda


def test_seed_hidden_rows_for_publish_flow(db_session):
    assert script.seed(db_session, 2032, active=False) == (3, 0)

    assert count(db_session, fiscal_year=2032, is_active=False) == 3
