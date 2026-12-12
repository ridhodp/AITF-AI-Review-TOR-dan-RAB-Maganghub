"""Unit kerja (Eselon I) dan satuan kerja (Eselon II) yang dikelola ROCAN.

Akun Satker dan baris Master RO menyimpan salinan kode dan nama unit, dan pengajuan
Satker mencocokkan unit akun dengan unit baris Master RO lewat kode. Karena itu,
mengubah unit ikut memperbarui salinannya dalam transaksi yang sama. Snapshot
hierarki di pengajuan yang sudah masuk tidak diubah.
"""
from __future__ import annotations

from sqlalchemy import exists, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.models.master_ro import MasterRORow
from app.models.unit import UnitEselon1, UnitEselon2
from app.models.user import User
from app.schemas.unit import Eselon2Input, UnitInput

UNIQUE_VIOLATION = "23505"
_COPIES = (MasterRORow, User)


class UnitNotFound(LookupError):
    pass


class UnitConflict(Exception):
    """Kode sudah dipakai (409)."""


def list_units(db: Session) -> list[UnitEselon1]:
    return db.scalars(select(UnitEselon1).options(selectinload(UnitEselon1.eselon2)).order_by(UnitEselon1.code)).all()


def unit_names(db: Session, eselon1_code: str, eselon2_code: str) -> tuple[str, str] | None:
    """Nama unit kerja dan satuan kerja untuk pasangan kode ini; ``None`` bila tidak ada di daftar."""
    row = db.execute(
        select(UnitEselon1.name, UnitEselon2.name)
        .join(UnitEselon2.eselon1)
        .where(UnitEselon1.code == eselon1_code, UnitEselon2.code == eselon2_code)
    ).first()
    return None if row is None else (row[0], row[1])


def _get(db: Session, model, unit_id, label: str):
    unit = db.get(model, unit_id)
    if unit is None:
        raise UnitNotFound(f"{label} tidak ditemukan")
    return unit


def _flush(db: Session, conflict: str) -> None:
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        if getattr(exc.orig, "pgcode", None) == UNIQUE_VIOLATION:
            raise UnitConflict(conflict) from exc
        raise


_E1, _E2 = "Unit kerja (Eselon I)", "Satuan kerja (Eselon II)"
_E1_TAKEN = "Kode unit kerja (Eselon I) ini sudah dipakai"
_E2_TAKEN = "Kode satuan kerja ini sudah dipakai di unit kerja tersebut"


def create_eselon1(db: Session, body: UnitInput) -> UnitEselon1:
    unit = UnitEselon1(code=body.code, name=body.name)
    db.add(unit)
    _flush(db, _E1_TAKEN)
    return unit


def update_eselon1(db: Session, unit_id, body: UnitInput) -> UnitEselon1:
    unit = _get(db, UnitEselon1, unit_id, _E1)
    old_code = unit.code
    unit.code, unit.name = body.code, body.name
    _flush(db, _E1_TAKEN)
    for model in _COPIES:
        db.execute(
            update(model).where(model.unit_eselon1_code == old_code)
            .values(unit_eselon1_code=body.code, unit_eselon1_name=body.name)
        )
    return unit


def _in_use(db: Session, eselon1_code: str, eselon2_code: str | None = None) -> bool:
    """Dipakai akun atau baris Master RO (yang menyimpan salinan kode unit)."""
    for model in _COPIES:
        conditions = [model.unit_eselon1_code == eselon1_code]
        if eselon2_code is not None:
            conditions.append(model.unit_eselon2_code == eselon2_code)
        if db.scalar(select(exists().where(*conditions))):
            return True
    return False


def delete_eselon1(db: Session, unit_id) -> None:
    unit = _get(db, UnitEselon1, unit_id, _E1)
    if unit.eselon2:
        raise UnitConflict("Unit kerja ini masih punya satuan kerja; hapus satuan kerjanya lebih dulu")
    if _in_use(db, unit.code):
        raise UnitConflict("Unit kerja ini dipakai akun atau Master RO, sehingga tidak bisa dihapus")
    db.delete(unit)
    db.flush()


def delete_eselon2(db: Session, unit_id) -> None:
    unit = _get(db, UnitEselon2, unit_id, _E2)
    if _in_use(db, unit.eselon1.code, unit.code):
        raise UnitConflict("Satuan kerja ini dipakai akun atau Master RO, sehingga tidak bisa dihapus")
    db.delete(unit)
    db.flush()


def create_eselon2(db: Session, body: Eselon2Input) -> UnitEselon2:
    _get(db, UnitEselon1, body.eselon1_id, _E1)
    unit = UnitEselon2(eselon1_id=body.eselon1_id, code=body.code, name=body.name)
    db.add(unit)
    _flush(db, _E2_TAKEN)
    return unit


def update_eselon2(db: Session, unit_id, body: Eselon2Input) -> UnitEselon2:
    """Kode, nama, dan unit kerja induknya boleh diubah."""
    unit = _get(db, UnitEselon2, unit_id, _E2)
    parent = _get(db, UnitEselon1, body.eselon1_id, _E1)
    old_pair = (unit.eselon1.code, unit.code)
    unit.eselon1, unit.code, unit.name = parent, body.code, body.name
    _flush(db, _E2_TAKEN)
    for model in _COPIES:
        db.execute(
            update(model)
            .where(model.unit_eselon1_code == old_pair[0], model.unit_eselon2_code == old_pair[1])
            .values(unit_eselon1_code=parent.code, unit_eselon1_name=parent.name,
                    unit_eselon2_code=body.code, unit_eselon2_name=body.name)
        )
    return unit
