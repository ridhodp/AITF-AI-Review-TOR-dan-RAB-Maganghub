"""Endpoint Master RO (kontrak §3.3).

**Dropdown pengajuan** (§3.3.2): Tahun anggaran → Program → Kegiatan → KRO → RO.
Setiap endpoint menerima seluruh kode induk, karena kode KRO dan RO hanya unik di
dalam induknya. Hanya baris **aktif** yang tampil.

- Satker otomatis hanya melihat baris milik unitnya (pasangan Eselon I + II).
- ROCAN melihat semua dan boleh menyaring dengan ``unit_eselon1_code`` /
  ``unit_eselon2_code``.
- Unit kerja dan satuan kerja untuk akun Satker ada di ``/units`` (``api/units.py``).

**Kelola baris** (§3.3.3, khusus ROCAN): Master RO diisi manual lewat form. Baris
baru tersembunyi sampai diaktifkan; baris yang sudah dipakai pengajuan tidak bisa
diubah atau dihapus, hanya dinonaktifkan.

**Struktur** (khusus ROCAN): pohon Program → Kegiatan → KRO → RO setahun untuk form bertingkat, dan ganti kode atau
nama satu tingkat untuk semua barisnya sekaligus.
"""
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.pagination import TOTAL_COUNT_HEADER, Page, paginate
from app.core.rbac import get_current_user, require_role
from app.models.user import UserRole
from app.schemas.master_ro import (
    ActivateYearResult,
    BulkActiveRequest,
    BulkActiveResult,
    CodeLabel,
    FiscalYearOption,
    MasterRORowAdmin,
    MasterRORowCreate,
    MasterRORowInput,
    MasterRORowResponse,
    StructureChange,
    StructureChangeResult,
    StructureNode,
)
from app.services import master_ro_service as service
from app.services.master_ro_service import RowConflict, RowNotFound, UnitFilter, UnitMissing

router = APIRouter(prefix="/master-data", tags=["Master Data"])

NO_ACTIVE_ROWS = "Tahun anggaran ini belum memiliki Master RO aktif"
_ERRORS = {
    404: {"description": "Tahun anggaran belum memiliki baris Master RO aktif"},
    422: {"description": "Query tidak valid, atau akun Satker belum memiliki Unit Eselon I/II"},
}

FiscalYear = Query(..., ge=2000, le=2100, description="Tahun anggaran, mis. 2026")
Eselon1Filter = Query(None, min_length=1, description="Saring per kode Eselon I (ROCAN/Super Admin)")
Eselon2Filter = Query(None, min_length=1, description="Saring per kode Eselon II (ROCAN/Super Admin)")


def _unit_filter(user, eselon1: str | None, eselon2: str | None) -> UnitFilter:
    """Satker selalu disaring per unit akunnya; query filter unit diabaikan untuknya."""
    if user.role == UserRole.SATKER:
        if not (user.unit_eselon1_code and user.unit_eselon2_code):
            raise HTTPException(
                status_code=422,
                detail="Akun Satker belum memiliki Unit Eselon I/II; hubungi Super Admin",
            )
        return UnitFilter(user.unit_eselon1_code, user.unit_eselon2_code)
    return UnitFilter(eselon1, eselon2)


def _active_year(db: Session, fiscal_year: int) -> int:
    if not service.has_active_rows(db, fiscal_year):
        raise HTTPException(status_code=404, detail=NO_ACTIVE_ROWS)
    return fiscal_year


@router.get("/fiscal-years", response_model=list[FiscalYearOption])
def list_fiscal_years(
    include_hidden: bool = Query(False, description="ROCAN: sertakan tahun yang semua barisnya masih tersembunyi"),
    user=Depends(get_current_user), db: Session = Depends(get_db),
):
    """Tahun anggaran yang memiliki minimal satu baris Master RO **aktif**, terbaru lebih dulu.

    ``include_hidden`` hanya berlaku untuk ROCAN (pengelola Master RO), agar tahun yang baru diimpor dan belum
    diaktifkan bisa dipilih di halaman Master RO. Peran lain tetap hanya melihat tahun yang bisa diajukan.
    """
    return service.fiscal_years(db, include_hidden=include_hidden and user.role == UserRole.ROCAN)


@router.get("/programs", response_model=list[CodeLabel], responses=_ERRORS)
def list_programs(
    fiscal_year: int = FiscalYear,
    unit_eselon1_code: str | None = Eselon1Filter,
    unit_eselon2_code: str | None = Eselon2Filter,
    user=Depends(require_role("satker", "rocan")),
    db: Session = Depends(get_db),
):
    unit = _unit_filter(user, unit_eselon1_code, unit_eselon2_code)
    return service.programs(db, _active_year(db, fiscal_year), unit)


@router.get("/activities", response_model=list[CodeLabel], responses=_ERRORS)
def list_activities(
    fiscal_year: int = FiscalYear,
    program_code: str = Query(..., min_length=1),
    unit_eselon1_code: str | None = Eselon1Filter,
    unit_eselon2_code: str | None = Eselon2Filter,
    user=Depends(require_role("satker", "rocan")),
    db: Session = Depends(get_db),
):
    unit = _unit_filter(user, unit_eselon1_code, unit_eselon2_code)
    return service.activities(db, _active_year(db, fiscal_year), unit, program_code)


@router.get("/kros", response_model=list[CodeLabel], responses=_ERRORS)
def list_kros(
    fiscal_year: int = FiscalYear,
    program_code: str = Query(..., min_length=1),
    activity_code: str = Query(..., min_length=1),
    unit_eselon1_code: str | None = Eselon1Filter,
    unit_eselon2_code: str | None = Eselon2Filter,
    user=Depends(require_role("satker", "rocan")),
    db: Session = Depends(get_db),
):
    unit = _unit_filter(user, unit_eselon1_code, unit_eselon2_code)
    return service.kros(db, _active_year(db, fiscal_year), unit, program_code, activity_code)


@router.get("/ros", response_model=list[MasterRORowResponse], responses=_ERRORS)
def list_ros(
    fiscal_year: int = FiscalYear,
    program_code: str = Query(..., min_length=1),
    activity_code: str = Query(..., min_length=1),
    kro_code: str = Query(..., min_length=1),
    unit_eselon1_code: str | None = Eselon1Filter,
    unit_eselon2_code: str | None = Eselon2Filter,
    user=Depends(require_role("satker", "rocan")),
    db: Session = Depends(get_db),
):
    """Baris RO lengkap. `id` dipakai sebagai `master_ro_row_id` di `POST /review-requests`."""
    unit = _unit_filter(user, unit_eselon1_code, unit_eselon2_code)
    return service.ros(db, _active_year(db, fiscal_year), unit, program_code, activity_code, kro_code)


# ---------------------------------------------------------------------------
# Kelola baris Master RO (ROCAN)
# ---------------------------------------------------------------------------

_ROW_ERRORS = {
    404: {"description": "Baris Master RO tidak ditemukan"},
    409: {"description": "Kombinasi sudah ada, atau baris sudah dipakai pengajuan"},
    422: {"description": "Pasangan unit tidak ada di daftar satuan kerja"},
}


def _row_error(exc: Exception) -> HTTPException:
    code = 404 if isinstance(exc, RowNotFound) else 422 if isinstance(exc, UnitMissing) else 409
    return HTTPException(status_code=code, detail=str(exc))


@router.get(
    "/rows",
    response_model=list[MasterRORowAdmin],
    responses={200: {"headers": {TOTAL_COUNT_HEADER: {"description": "Jumlah total baris", "schema": {"type": "integer"}}}}},
)
def list_rows(
    response: Response,
    fiscal_year: int | None = Query(None, ge=2000, le=2100),
    is_active: bool | None = Query(None, description="true: hanya yang tampil; false: hanya yang tersembunyi"),
    q: str | None = Query(None, max_length=200, description="Cari kode atau nama Program, Kegiatan, KRO, RO, atau unit"),
    page: Page = Depends(),
    _user=Depends(require_role("rocan")),
    db: Session = Depends(get_db),
):
    """**Semua baris** untuk halaman kelola, termasuk yang tersembunyi. Urut tahun terbaru, lalu hierarki."""
    rows = paginate(service.admin_query(db, fiscal_year, is_active, q), page, response)
    return [service.to_admin(db, row) for row in rows]


@router.post("/rows", response_model=list[MasterRORowAdmin], status_code=status.HTTP_201_CREATED, responses=_ROW_ERRORS)
def create_rows(body: MasterRORowCreate, user=Depends(require_role("rocan")), db: Session = Depends(get_db)):
    """**Tambah satu RO untuk satu atau lebih satuan kerja**: satu baris per satuan kerja, semuanya atau tidak sama sekali.
    Baris baru **tersembunyi** sampai diaktifkan."""
    try:
        rows = service.create_rows(db, user, body)
    except (RowConflict, UnitMissing) as exc:
        raise _row_error(exc)
    db.commit()
    for row in rows:
        db.refresh(row)
    return [service.to_admin(db, row) for row in rows]


@router.put("/rows/{row_id}", response_model=MasterRORowAdmin, responses=_ROW_ERRORS)
def update_row(row_id: UUID, body: MasterRORowInput, _user=Depends(require_role("rocan")), db: Session = Depends(get_db)):
    """Ubah baris yang belum dipakai pengajuan. Status tampil/tersembunyi tidak berubah."""
    try:
        row = service.update_row(db, row_id, body)
    except (RowNotFound, RowConflict, UnitMissing) as exc:
        raise _row_error(exc)
    db.commit()
    db.refresh(row)
    return service.to_admin(db, row)


@router.delete("/rows/{row_id}", status_code=status.HTTP_204_NO_CONTENT, responses=_ROW_ERRORS)
def delete_row(row_id: UUID, _user=Depends(require_role("rocan")), db: Session = Depends(get_db)):
    """Hapus baris yang belum dipakai pengajuan. Baris yang sudah dipakai cukup dinonaktifkan."""
    try:
        service.delete_row(db, row_id)
    except (RowNotFound, RowConflict) as exc:
        raise _row_error(exc)
    db.commit()


def _set_active(db: Session, row_id: UUID, active: bool) -> MasterRORowAdmin:
    try:
        row = service.set_active(db, row_id, active)
    except RowNotFound as exc:
        raise _row_error(exc)
    db.commit()
    db.refresh(row)
    return service.to_admin(db, row)


@router.post("/rows/{row_id}/activate", response_model=MasterRORowAdmin, responses=_ROW_ERRORS)
def activate_row(row_id: UUID, _user=Depends(require_role("rocan")), db: Session = Depends(get_db)):
    """Tampilkan baris di dropdown pengajuan."""
    return _set_active(db, row_id, True)


@router.post("/rows/{row_id}/deactivate", response_model=MasterRORowAdmin, responses=_ROW_ERRORS)
def deactivate_row(row_id: UUID, _user=Depends(require_role("rocan")), db: Session = Depends(get_db)):
    """Sembunyikan baris dari dropdown. Pengajuan yang sudah memakainya tidak terpengaruh."""
    return _set_active(db, row_id, False)


@router.get("/structure", response_model=list[StructureNode])
def get_structure(fiscal_year: int = FiscalYear, _user=Depends(require_role("rocan")), db: Session = Depends(get_db)):
    """Pohon Program → Kegiatan → KRO → RO satu tahun untuk form bertingkat, **termasuk baris tersembunyi**, dengan
    jumlah baris di bawah setiap simpul."""
    return service.structure(db, fiscal_year)


@router.put("/structure", response_model=StructureChangeResult, responses=_ROW_ERRORS)
def change_structure(body: StructureChange, _user=Depends(require_role("rocan")), db: Session = Depends(get_db)):
    """**Ganti kode dan/atau nama satu Program, Kegiatan, KRO, atau RO untuk semua barisnya** di tahun itu, termasuk
    yang sudah dipakai pengajuan (pengajuan menyimpan salinan hierarkinya sendiri). Tahun lain tidak berubah. Kode baru
    yang sudah ada ditolak (409), tidak digabung."""
    try:
        changed = service.rename_node(db, body.fiscal_year, body.level, body.path, body.code, body.name)
    except (RowNotFound, RowConflict) as exc:
        raise _row_error(exc)
    db.commit()
    return StructureChangeResult(changed=changed)


@router.post("/rows/bulk-active", response_model=BulkActiveResult)
def set_all_rows_active(body: BulkActiveRequest, _user=Depends(require_role("rocan")), db: Session = Depends(get_db)):
    """**Aktifkan atau sembunyikan semua baris** (satu tahun, atau semua tahun bila `fiscal_year` kosong).

    Menyembunyikan baris berarti Satuan Kerja tidak bisa lagi memilihnya untuk pengajuan baru; pengajuan yang sudah
    memakainya tidak terpengaruh.
    """
    changed = service.set_all_active(db, body.active, body.fiscal_year)
    db.commit()
    active_count, total = service.row_counts(db, body.fiscal_year)
    return BulkActiveResult(active=body.active, fiscal_year=body.fiscal_year, changed=changed,
                            active_row_count=active_count, total_row_count=total)


@router.post("/fiscal-years/{fiscal_year}/activate", response_model=ActivateYearResult)
def activate_fiscal_year(fiscal_year: int, _user=Depends(require_role("rocan")), db: Session = Depends(get_db)):
    """**Terbitkan satu tahun**: semua baris tersembunyi pada tahun itu diaktifkan sekaligus."""
    if not 2000 <= fiscal_year <= 2100:
        raise HTTPException(status_code=422, detail="Tahun anggaran harus antara 2000 dan 2100")
    activated = service.activate_year(db, fiscal_year)
    db.commit()
    counts = {option.fiscal_year: option.active_row_count for option in service.fiscal_years(db)}
    return ActivateYearResult(fiscal_year=fiscal_year, activated=activated, active_row_count=counts.get(fiscal_year, 0))
