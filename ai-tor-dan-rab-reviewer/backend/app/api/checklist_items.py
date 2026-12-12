"""Kelola checklist per item (halaman tabel ROCAN, kontrak §3.7.1).

ROCAN melihat satu checklist yang berlaku; Satuan Kerja hanya boleh melihat (item aktif saja), tanpa mengubah apa pun. Versi dikelola otomatis di belakang layar
(lihat ``checklist_service._edit``); item buatan ROCAN boleh dihapus, pemeriksaan bawaan hanya dinonaktifkan.
"""
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.rbac import require_role
from app.models.user import UserRole
from app.models.reference_document import ReferenceDocument, ReferenceDocumentStatus
from app.schemas.checklist import ChecklistItemStatus, ChecklistItemsView, ChecklistItemWrite
from app.services import checklist_service as service
from app.services.ingestion_data_acuan.categories import DOC_ACUAN_CATEGORIES
from app.services.review.sections import section_options
from app.services.checklist_service import ChecklistItemConflict, ChecklistItemLocked, ChecklistItemNotFound

router = APIRouter(prefix="/checklist/items", tags=["checklist-items"])

_NOT_FOUND = "Item checklist tidak ditemukan"
_LOCKED = "Pemeriksaan bawaan tidak bisa diubah; hanya bisa diaktifkan atau dinonaktifkan"
_ERRORS = {
    404: {"description": _NOT_FOUND},
    409: {"description": "Perubahan bertentangan dengan checklist yang berlaku, mis. membuat checklist aktif tidak lengkap"},
}


def _apply(action) -> None:
    """Terjemahkan exception service menjadi kode status HTTP."""
    try:
        action()
    except ChecklistItemNotFound:
        raise HTTPException(status_code=404, detail=_NOT_FOUND)
    except ChecklistItemLocked as exc:
        raise HTTPException(status_code=409, detail=str(exc) or _LOCKED)
    except ChecklistItemConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc))


# Isian internal yang tidak perlu dibaca Satuan Kerja.
_INTERNAL_FIELDS = ("executor", "parent_item_id")


def _for_satker(view: dict[str, Any]) -> dict[str, Any]:
    """Tampilan baca-saja untuk Satuan Kerja: hanya item aktif (yang benar-benar dipakai memeriksa), tanpa isian internal."""
    items = [{key: value for key, value in item.items() if key not in _INTERNAL_FIELDS}
             for item in view["items"] if item.get("enabled", True)]
    return {"checklist_id": None, "is_active": view["is_active"], "missing": [], "items": items}


@router.get("", response_model=ChecklistItemsView)
def list_items(user=Depends(require_role("rocan", "satker")), db: Session = Depends(get_db)):
    """**Checklist yang berlaku**: semua item Screening 1 berurutan. Kategorisasi ada di `/categories`.

    `missing` menjelaskan yang masih kurang selama checklist belum aktif. Satuan Kerja hanya melihat item aktif.
    """
    view = service.items_view(db)
    return _for_satker(view) if user.role == UserRole.SATKER else view


@router.get("/tor-sections", response_model=list[dict[str, str]])
def tor_section_options(user=Depends(require_role("rocan", "satker"))):
    """**Pilihan bagian TOR** untuk dropdown item: `[{key, label}]`. Sinonim judul dikelola di backend."""
    return section_options()


@router.get("/reference-types", response_model=list[dict[str, Any]])
def reference_type_options(user=Depends(require_role("rocan", "satker")), db: Session = Depends(get_db)):
    """**Pilihan jenis dokumen acuan** untuk item `llm_rag`: `[{key, label, documents}]`.

    `documents` = jumlah dokumen acuan aktif (sudah masuk indeks) berjenis itu; 0 berarti pencarian untuk jenis itu
    tidak akan menemukan apa pun. Kosong berarti semua jenis dicari.
    """
    counts = dict(db.execute(
        select(ReferenceDocument.doc_type, func.count())
        .where(ReferenceDocument.status == ReferenceDocumentStatus.ACTIVE).group_by(ReferenceDocument.doc_type)
    ).all())
    return [{"key": key, "label": label, "documents": counts.get(key, 0)} for key, label in DOC_ACUAN_CATEGORIES.items()]


@router.get("/{item_id}", response_model=dict, responses={404: {"description": _NOT_FOUND}})
def get_item(item_id: UUID, user=Depends(require_role("rocan")), db: Session = Depends(get_db)):
    """Satu item checklist yang berlaku."""
    try:
        return service.get_item(db, item_id)
    except ChecklistItemNotFound:
        raise HTTPException(status_code=404, detail=_NOT_FOUND)


@router.post("", response_model=ChecklistItemsView, status_code=status.HTTP_201_CREATED, responses=_ERRORS)
def create_item(body: ChecklistItemWrite, user=Depends(require_role("rocan")), db: Session = Depends(get_db)):
    """**Tambah item** buatan ROCAN (aktif). Jenis kategorisasi tidak lagi diterima: lihat `/categories`.

    Checklist yang sudah dipakai review disalin dulu menjadi versi baru; checklist yang
    menjadi lengkap langsung aktif.
    """
    _apply(lambda: service.create_item(db, user, body))
    return service.items_view(db)


@router.put("/{item_id}", response_model=ChecklistItemsView, responses=_ERRORS)
def update_item(item_id: UUID, body: ChecklistItemWrite, user=Depends(require_role("rocan")), db: Session = Depends(get_db)):
    """**Ubah item** buatan ROCAN. Pemeriksaan bawaan → 409 (hanya status yang bisa diubah)."""
    _apply(lambda: service.update_item(db, user, item_id, body))
    return service.items_view(db)


@router.delete("/{item_id}", response_model=ChecklistItemsView, responses=_ERRORS)
def delete_item(item_id: UUID, user=Depends(require_role("rocan")), db: Session = Depends(get_db)):
    """**Hapus item** buatan ROCAN. Pemeriksaan bawaan → 409 (nonaktifkan saja); item yang masih punya sub-item → 409.

    Hasil review yang sudah berjalan tidak berubah: versi checklist lama tetap utuh.
    """
    _apply(lambda: service.delete_item(db, user, item_id))
    return service.items_view(db)


@router.patch("/{item_id}/status", response_model=ChecklistItemsView, responses=_ERRORS)
def set_item_status(item_id: UUID, body: ChecklistItemStatus, user=Depends(require_role("rocan")), db: Session = Depends(get_db)):
    """**Aktifkan/nonaktifkan** item mana pun.

    Menonaktifkan item yang membuat checklist aktif tidak lengkap → 409.
    """
    _apply(lambda: service.set_item_status(db, user, item_id, body.enabled))
    return service.items_view(db)
