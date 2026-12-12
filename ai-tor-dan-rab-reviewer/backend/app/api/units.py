"""Unit kerja (Eselon I) dan satuan kerja (Eselon II).

ROCAN menambah, mengubah, dan menghapus unit (yang tidak dipakai). Super Admin membaca daftarnya untuk membuat akun
Satker. Mengubah unit ikut memperbarui unit pada akun Satker dan baris Master RO.
"""
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.rbac import require_role
from app.schemas.unit import Eselon1Response, Eselon2Input, Eselon2Response, UnitInput
from app.services import unit_service as service
from app.services.unit_service import UnitConflict, UnitNotFound

router = APIRouter(prefix="/units", tags=["Satuan Kerja"])

_ERRORS = {404: {"description": "Unit tidak ditemukan"}, 409: {"description": "Kode sudah dipakai, atau unit masih dipakai"}}


def _http(exc: Exception) -> HTTPException:
    return HTTPException(status_code=404 if isinstance(exc, UnitNotFound) else 409, detail=str(exc))


def _call(db: Session, fn, *args):
    try:
        unit = fn(db, *args)
    except (UnitNotFound, UnitConflict) as exc:
        raise _http(exc) from exc
    db.commit()
    db.refresh(unit)
    return unit


def _delete(db: Session, fn, unit_id) -> None:
    try:
        fn(db, unit_id)
    except (UnitNotFound, UnitConflict) as exc:
        raise _http(exc) from exc
    db.commit()


@router.get("", response_model=list[Eselon1Response])
def list_units(_user=Depends(require_role("rocan", "super_admin")), db: Session = Depends(get_db)):
    """Unit kerja (Eselon I) beserta satuan kerja (Eselon II) di bawahnya, urut kode."""
    return service.list_units(db)


@router.post("/eselon1", response_model=Eselon1Response, status_code=status.HTTP_201_CREATED, responses=_ERRORS)
def create_eselon1(body: UnitInput, _user=Depends(require_role("rocan")), db: Session = Depends(get_db)):
    return _call(db, service.create_eselon1, body)


@router.put("/eselon1/{unit_id}", response_model=Eselon1Response, responses=_ERRORS)
def update_eselon1(unit_id: UUID, body: UnitInput, _user=Depends(require_role("rocan")), db: Session = Depends(get_db)):
    return _call(db, service.update_eselon1, unit_id, body)


@router.post("/eselon2", response_model=Eselon2Response, status_code=status.HTTP_201_CREATED, responses=_ERRORS)
def create_eselon2(body: Eselon2Input, _user=Depends(require_role("rocan")), db: Session = Depends(get_db)):
    return _call(db, service.create_eselon2, body)


@router.put("/eselon2/{unit_id}", response_model=Eselon2Response, responses=_ERRORS)
def update_eselon2(unit_id: UUID, body: Eselon2Input, _user=Depends(require_role("rocan")), db: Session = Depends(get_db)):
    return _call(db, service.update_eselon2, unit_id, body)

@router.delete("/eselon1/{unit_id}", status_code=status.HTTP_204_NO_CONTENT, responses=_ERRORS)
def delete_eselon1(unit_id: UUID, _user=Depends(require_role("rocan")), db: Session = Depends(get_db)):
    """Hapus unit kerja yang tidak punya satuan kerja dan tidak dipakai akun atau Master RO."""
    _delete(db, service.delete_eselon1, unit_id)


@router.delete("/eselon2/{unit_id}", status_code=status.HTTP_204_NO_CONTENT, responses=_ERRORS)
def delete_eselon2(unit_id: UUID, _user=Depends(require_role("rocan")), db: Session = Depends(get_db)):
    """Hapus satuan kerja yang tidak dipakai akun atau Master RO."""
    _delete(db, service.delete_eselon2, unit_id)
