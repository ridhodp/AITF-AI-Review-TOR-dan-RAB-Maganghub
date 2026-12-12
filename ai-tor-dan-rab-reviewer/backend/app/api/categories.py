"""Kategori RO yang dikelola oleh ROCAN."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.rbac import get_current_user, require_role
from app.schemas.category import CategoryCode, CategoryOrder, CategoryResponse, CategoryStatus, CategoryUpdate
from app.services import category_service as service
from app.services.category_service import CategoryLocked, CategoryNotFound, InvalidCategoryOrder

router = APIRouter(prefix="/categories", tags=["categories"])

_LOCKED = "Kategori cadangan selalu aktif"


def _found(action):
    try:
        return action()
    except CategoryNotFound:
        raise HTTPException(status_code=404, detail="Kategori tidak ditemukan")
    except CategoryLocked as exc:
        raise HTTPException(status_code=409, detail=str(exc))


def _view(db: Session, code: str) -> CategoryResponse:
    for row in service.category_views(db):
        if row.code == code:
            return row
    raise CategoryNotFound()


@router.get("", response_model=list[CategoryResponse])
def list_categories(user=Depends(get_current_user), db: Session = Depends(get_db)):
    """Daftar kategori menurut urutan Screening 2."""
    return service.category_views(db)


@router.post("", response_model=CategoryResponse, status_code=201)
def create_category(body: CategoryUpdate, user=Depends(require_role("rocan")), db: Session = Depends(get_db)):
    category = _found(lambda: service.create_category(db, body))
    return _view(db, category.code)


# Sebelum rute "/{code}": "order" bukan kode kategori.
@router.put("/order", response_model=list[CategoryResponse],
            responses={422: {"description": "Daftar tidak memuat tepat semua kategori selain kategori cadangan"}})
def reorder_categories(body: CategoryOrder, user=Depends(require_role("rocan")), db: Session = Depends(get_db)):
    """**Atur urutan kategori.** `codes` = semua kategori selain RO Non-Strategis, dari nomor terkecil.

    Nomor tampilan dan urutan pengecekan kategori mengikuti urutan baru untuk pengajuan dan review berikutnya;
    pengajuan yang sudah dikirim tetap menampilkan nomor dan nama saat diajukan.
    """
    try:
        service.reorder_categories(db, body.codes)
    except InvalidCategoryOrder as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return service.category_views(db)


@router.get("/{code}", response_model=CategoryResponse)
def get_category(code: CategoryCode, user=Depends(get_current_user), db: Session = Depends(get_db)):
    return _found(lambda: _view(db, code))


@router.put("/{code}", response_model=CategoryResponse)
def update_category(code: CategoryCode, body: CategoryUpdate, user=Depends(require_role("rocan")), db: Session = Depends(get_db)):
    """**Ubah kategori**: nama, deskripsi, dan seluruh daftar kriteria."""
    _found(lambda: service.update_category(db, code, body))
    return _view(db, code)


@router.delete("/{code}", status_code=204, responses={409: {"description": "Kategori cadangan atau sudah dipakai pengajuan"}})
def delete_category(code: CategoryCode, user=Depends(require_role("rocan")), db: Session = Depends(get_db)):
    """Hapus kategori yang belum dipakai pengajuan. Yang sudah dipakai cukup dinonaktifkan."""
    _found(lambda: service.delete_category(db, code))


@router.patch("/{code}/status", response_model=CategoryResponse, responses={409: {"description": _LOCKED}})
def set_category_status(code: CategoryCode, body: CategoryStatus, user=Depends(require_role("rocan")), db: Session = Depends(get_db)):
    """Aktifkan/nonaktifkan kategori. Kategori cadangan selalu aktif."""
    _found(lambda: service.set_category_status(db, code, body.is_active))
    return _view(db, code)
