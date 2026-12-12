"""ROCAN endpoints for manual checklist CRUD, version activation, and deleting unused drafts."""
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.pagination import Page, paginate
from app.core.rbac import require_role
from app.schemas.checklist import ChecklistItemsUpdate, ChecklistVersionCreate, ChecklistVersionResponse
from app.models.checklist_version import ChecklistVersion
from app.services.checklist_service import (
    ChecklistActive,
    ChecklistIncomplete,
    ChecklistInvalid,
    ChecklistVersionInUse,
    activate_checklist,
    create_checklist,
    get_active_checklist,
    get_checklist,
    checklists_query,
    delete_checklist,
    update_checklist_items,
    versions_in_use,
)

router = APIRouter(prefix="/checklists", tags=["checklists"])

_ITEM_ERRORS = {422: {"description": "Item belum lengkap (section, method, executor) atau melanggar aturan; semua masalah dirangkum dalam satu pesan"}}
_INCOMPLETE = "Aktivasi ditolak karena Screening 1 atau Screening 2 masih kosong"
_NOT_FOUND = "Versi checklist tidak ditemukan"
_IN_USE = "Versi checklist ini sudah dipakai untuk review dan tidak bisa diubah; buat versi baru"
_RESPONSE_FIELDS = ("id", "nama_versi", "screening_1_items", "screening_2_items", "is_active", "created_by", "created_at")


def _responses(db: Session, versions: list[ChecklistVersion]) -> list[ChecklistVersionResponse]:
    """Bangun respons beserta ``in_use``; satu query untuk semua versi dalam halaman."""
    used = versions_in_use(db, [version.id for version in versions])
    return [
        ChecklistVersionResponse(**{name: getattr(version, name) for name in _RESPONSE_FIELDS}, in_use=version.id in used)
        for version in versions
    ]


def _response(db: Session, version: ChecklistVersion) -> ChecklistVersionResponse:
    return _responses(db, [version])[0]


def _invalid(exc: ChecklistInvalid) -> HTTPException:
    """Satu pesan teks berisi semua masalah, agar ROCAN bisa memperbaikinya sekaligus."""
    return HTTPException(status_code=422, detail="Checklist belum valid: " + "; ".join(exc.problems))


@router.post(
    "",
    response_model=ChecklistVersionResponse,
    status_code=status.HTTP_201_CREATED,
    responses={422: {"description": f"{_ITEM_ERRORS[422]['description']}. {_INCOMPLETE} (activate=true)"}},
)
def create_checklist_version(
    payload: ChecklistVersionCreate,
    user=Depends(require_role("rocan")),
    db: Session = Depends(get_db),
):
    """**Buat versi checklist.** Screening yang `null` atau tidak dikirim disimpan kosong.

    Isi bertahap lewat `PUT /checklists/{id}/items`. Versi baru tidak aktif kecuali
    `activate: true`, yang hanya diterima bila kedua screening terisi.
    """
    try:
        version = create_checklist(
            db, user, payload.nama_versi, payload.screening_1_items,
            payload.screening_2_items, payload.activate,
        )
    except ChecklistInvalid as exc:
        raise _invalid(exc)
    except ChecklistIncomplete as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return _response(db, version)


@router.get("", response_model=list[ChecklistVersionResponse])
def checklist_history(
    response: Response,
    page: Page = Depends(),
    user=Depends(require_role("rocan")),
    db: Session = Depends(get_db),
):
    """Riwayat versi checklist, terbaru dulu. Paginasi `limit`/`offset`; total di `X-Total-Count`."""
    return _responses(db, paginate(checklists_query(db), page, response))


@router.get("/active", response_model=ChecklistVersionResponse)
def active_checklist(user=Depends(require_role("rocan")), db: Session = Depends(get_db)):
    version = get_active_checklist(db)
    if version is None:
        raise HTTPException(status_code=404, detail="Belum ada checklist aktif")
    return _response(db, version)


@router.get("/{checklist_id}", response_model=ChecklistVersionResponse, responses={404: {"description": _NOT_FOUND}})
def get_checklist_version(checklist_id: UUID, user=Depends(require_role("rocan")), db: Session = Depends(get_db)):
    """Satu versi checklist beserta itemnya."""
    version = get_checklist(db, checklist_id)
    if version is None:
        raise HTTPException(status_code=404, detail=_NOT_FOUND)
    return _response(db, version)


@router.put(
    "/{checklist_id}/items",
    response_model=ChecklistVersionResponse,
    responses={**_ITEM_ERRORS, 409: {"description": "Versi sudah dipakai review; buat versi baru"}},
)
def edit_checklist_items(
    checklist_id: UUID,
    payload: ChecklistItemsUpdate,
    user=Depends(require_role("rocan")),
    db: Session = Depends(get_db),
):
    """**Ubah isi versi.** Screening yang `null` atau tidak dikirim tidak diubah.

    Daftar yang dikirim mengganti seluruh isi screening itu. Daftar kosong ditolak.
    """
    try:
        version = update_checklist_items(db, checklist_id, payload.screening_1_items, payload.screening_2_items)
    except ChecklistInvalid as exc:
        raise _invalid(exc)
    except ChecklistVersionInUse:
        raise HTTPException(status_code=409, detail=_IN_USE)
    if version is None:
        raise HTTPException(status_code=404, detail=_NOT_FOUND)
    return _response(db, version)


@router.post(
    "/{checklist_id}/activate",
    response_model=ChecklistVersionResponse,
    responses={404: {"description": _NOT_FOUND}, 422: {"description": _INCOMPLETE}},
)
def set_active_checklist(
    checklist_id: UUID,
    user=Depends(require_role("rocan")),
    db: Session = Depends(get_db),
):
    version = get_checklist(db, checklist_id)
    if version is None:
        raise HTTPException(status_code=404, detail=_NOT_FOUND)
    try:
        activate_checklist(db, version)
    except ChecklistIncomplete as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    db.commit()
    db.refresh(version)
    return _response(db, version)


@router.delete(
    "/{checklist_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        404: {"description": _NOT_FOUND},
        409: {"description": "Versi sedang aktif, atau sudah dipakai review"},
    },
)
def remove_checklist_version(
    checklist_id: UUID,
    user=Depends(require_role("rocan")),
    db: Session = Depends(get_db),
) -> Response:
    """**Hapus versi** yang tidak aktif dan belum pernah dipakai review, mis. draf yang batal.

    Versi yang sudah dipakai review tetap disimpan sebagai jejak audit hasil review lama.
    """
    try:
        deleted = delete_checklist(db, checklist_id)
    except ChecklistActive:
        raise HTTPException(status_code=409, detail="Versi checklist yang sedang aktif tidak bisa dihapus; aktifkan versi lain dulu")
    except ChecklistVersionInUse:
        raise HTTPException(status_code=409, detail="Versi checklist ini sudah dipakai untuk review dan tidak bisa dihapus")
    if not deleted:
        raise HTTPException(status_code=404, detail=_NOT_FOUND)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
