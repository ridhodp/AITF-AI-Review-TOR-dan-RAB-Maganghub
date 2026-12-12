from uuid import uuid4

import pytest
from sqlalchemy import select

from app.models.master_ro import MasterRORow
from app.models.user import User, UserRole
from scripts.import_master_ro import Assignment, SourceRO, SourceUnit, apply_plan, build_plan

pytestmark = pytest.mark.integration


def test_import_preserves_codes_and_reimport_keeps_the_same_row(db_session):
    actor = User(username=f"R{uuid4().hex[:12]}", hashed_password="x", role=UserRole.ROCAN)
    db_session.add(actor)
    db_session.commit()
    source = SourceRO(
        kode_lengkap="059.GH.0002.PBM.001", kode_program="059.GH", program="Program contoh",
        kode_kegiatan="0002", kegiatan="Kegiatan contoh", kode_kro="PBM", kro="KRO contoh",
        kode_ro="001", ro="RO contoh", aktif=True,
    )
    unit = SourceUnit(kode_uke1="91", unit_kerja="Unit uji", kode_uke2="91.01", nama="Satker uji", aktif=True)
    assignment = Assignment(kode_lengkap=source.kode_lengkap, fiscal_year=2027, unit_eselon1_code="91",
                            unit_eselon2_code="91.01")
    plan, _, _ = build_plan([source], [unit], [assignment])
    assert apply_plan(db_session, actor.username, plan, publish=True) == (1, 0)
    assert apply_plan(db_session, actor.username, plan, publish=True) == (0, 1)
    row = db_session.scalar(select(MasterRORow).filter_by(program_code="059.GH"))
    assert (row.ro_code, row.activity_code, row.unit_eselon2_code, row.is_active) == ("001", "0002", "91.01", True)

    unknown = assignment.model_copy(update={"unit_eselon2_code": "91.02"})
    with pytest.raises(ValueError, match="tidak dikenal"):
        build_plan([source], [unit], [unknown])
