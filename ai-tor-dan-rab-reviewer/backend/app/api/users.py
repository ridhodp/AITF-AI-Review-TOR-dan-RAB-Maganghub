"""Super Admin endpoints for managing user accounts."""

import logging
from uuid import UUID

import redis
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.pagination import Page, paginate
from app.core.rbac import require_role
from app.core.security import hash_password
from app.models.user import User, UserRole
from app.schemas.user import UserCreate, UserResponse, UserUpdate
from app.services import unit_service

logger = logging.getLogger(__name__)

UNIQUE_VIOLATION = "23505"  # kode error PostgreSQL untuk pelanggaran UNIQUE


DUPLICATE_USERNAME = "Username sudah dipakai"


def _username_taken(db: Session, username: str, exclude_id=None) -> bool:
    """Tanpa membedakan huruf besar/kecil, sama seperti index lower(username)."""
    query = db.query(User).filter(func.lower(User.username) == username.lower())
    if exclude_id is not None:
        query = query.filter(User.id != exclude_id)
    return query.first() is not None


def _raise_if_duplicate_username(exc: IntegrityError) -> None:
    """Hanya pelanggaran keunikan yang berarti username kembar.

    Pelanggaran lain (mis. kolom wajib kosong) adalah bug, jadi tidak disamarkan
    sebagai 409 "Username sudah dipakai"; pemanggil melempar ulang exception aslinya.
    """
    if getattr(exc.orig, "pgcode", None) == UNIQUE_VIOLATION:
        raise HTTPException(status_code=409, detail=DUPLICATE_USERNAME) from exc
router = APIRouter(prefix="/users", tags=["Manajemen Pengguna"])


def _get_redis() -> redis.Redis:
    return redis.from_url(settings.REDIS_URL, decode_responses=True)


def _revoke_user_sessions(user_id: str) -> None:
    """Invalidate every refresh session for a user."""
    try:
        client = _get_redis()
        keys = list(client.scan_iter(f"refresh:{user_id}:*"))
        if keys:
            client.delete(*keys)
    except Exception as exc:
        logger.exception("Gagal mencabut sesi pengguna %s", user_id)
        raise HTTPException(status_code=503, detail="Layanan sesi sementara tidak tersedia") from exc


# Unit Eselon wajib untuk Satker dan harus kosong untuk peran lain (PRD K-05, K-06,
# FR-USR-03; kontrak §3.2).
UNIT_FIELDS = ("unit_eselon1_code", "unit_eselon1_name", "unit_eselon2_code", "unit_eselon2_name")


def _clean_unit(value: str | None) -> str | None:
    """Trim spasi; string kosong dianggap tidak diisi."""
    if value is None:
        return None
    value = value.strip()
    return value or None


def _resolve_units(db: Session, role: UserRole, units: dict[str, str | None], check_units: bool) -> dict:
    """Periksa unit pada kondisi AKHIR akun (bukan hanya isi request).

    Satker cukup mengirim **kode** Eselon I dan II. Bila unit dibuat atau diubah
    (``check_units``), pasangan kode harus ada di daftar satuan kerja yang dikelola
    ROCAN, dan namanya diambil dari sana (nama yang dikirim diabaikan). Unit yang
    tidak berubah tidak diperiksa ulang.
    """
    if role == UserRole.SATKER:
        e1, e2 = units.get("unit_eselon1_code"), units.get("unit_eselon2_code")
        if not (e1 and e2):
            raise HTTPException(status_code=422, detail="Akun Satker wajib memiliki kode Unit Eselon I dan II")
        if not check_units:
            return units
        names = unit_service.unit_names(db, e1, e2)
        if names is None:
            raise HTTPException(
                status_code=422,
                detail=f"Unit Eselon I {e1} / Eselon II {e2} tidak ditemukan di daftar satuan kerja",
            )
        return {**units, "unit_eselon1_name": names[0], "unit_eselon2_name": names[1]}
    else:
        filled = [field for field in UNIT_FIELDS if units.get(field)]
        if filled:
            raise HTTPException(
                status_code=422,
                detail=f"Unit Eselon hanya untuk peran satker; kosongkan: {', '.join(filled)}",
            )
        return units


@router.post("", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreate,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_role("super_admin")),
) -> User:
    units = _resolve_units(
        db, payload.role, {field: _clean_unit(getattr(payload, field)) for field in UNIT_FIELDS}, check_units=True,
    )
    if _username_taken(db, payload.username):
        raise HTTPException(status_code=409, detail=DUPLICATE_USERNAME)
    user = User(
        username=payload.username,
        hashed_password=hash_password(payload.password),
        role=payload.role,
        is_active=True,
        **units,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        _raise_if_duplicate_username(exc)
        raise
    db.refresh(user)
    return user


@router.get("", response_model=list[UserResponse])
def list_users(
    response: Response,
    role: UserRole | None = Query(default=None),
    page: Page = Depends(),
    db: Session = Depends(get_db),
    _admin: User = Depends(require_role("super_admin")),
) -> list[User]:
    """Daftar akun, terbaru dulu. Paginasi `limit`/`offset`; total di header `X-Total-Count`."""
    query = db.query(User)
    if role is not None:
        query = query.filter(User.role == role)
    return paginate(query.order_by(User.created_at.desc(), User.id.desc()), page, response)


@router.put("/{user_id}", response_model=UserResponse)
def update_user(
    user_id: UUID,
    payload: UserUpdate,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_role("super_admin")),
) -> User:
    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise HTTPException(status_code=404, detail="Pengguna tidak ditemukan")
    was_active = user.is_active
    values = payload.model_dump(exclude_unset=True)
    for field in UNIT_FIELDS:
        if field in values:
            values[field] = _clean_unit(values[field])
    # Gabungkan request dengan data lama, lalu validasi kondisi akhirnya.
    final_role = values.get("role", user.role)
    final_units = {field: values[field] if field in values else getattr(user, field) for field in UNIT_FIELDS}
    unit_changed = any(field in values for field in UNIT_FIELDS) or (
        final_role == UserRole.SATKER and user.role != UserRole.SATKER
    )
    resolved = _resolve_units(db, final_role, final_units, check_units=unit_changed)
    if final_role == UserRole.SATKER and unit_changed:
        values.update({field: resolved[field] for field in UNIT_FIELDS})
    if "password" in values:
        values["hashed_password"] = hash_password(values.pop("password"))
    if "username" in values and _username_taken(db, values["username"], exclude_id=user.id):
        raise HTTPException(status_code=409, detail=DUPLICATE_USERNAME)
    for key, value in values.items():
        setattr(user, key, value)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        _raise_if_duplicate_username(exc)
        raise
    db.refresh(user)
    if "is_active" in values and was_active and not user.is_active:
        _revoke_user_sessions(str(user.id))
    return user


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user(
    user_id: UUID,
    permanent: bool = Query(False, description="true: hapus akun; false: hanya nonaktifkan dan cabut sesi"),
    db: Session = Depends(get_db),
    admin: User = Depends(require_role("super_admin")),
) -> None:
    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise HTTPException(status_code=404, detail="Pengguna tidak ditemukan")
    if permanent:
        if user.id == admin.id:
            raise HTTPException(status_code=409, detail="Akun sendiri tidak bisa dihapus")
        try:
            db.delete(user)
            db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(
                status_code=409,
                detail="Akun ini sudah punya pengajuan atau riwayat lain, sehingga tidak bisa dihapus; nonaktifkan saja",
            )
        _revoke_user_sessions(str(user_id))
        return
    if user.is_active:
        user.is_active = False
        db.commit()
    _revoke_user_sessions(str(user.id))
