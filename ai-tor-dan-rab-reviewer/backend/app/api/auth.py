"""
Endpoint autentikasi: login, refresh token, dan logout.

Alur sesi:
- Login  → buat access + refresh token; simpan refresh token di Redis dengan TTL.
- Refresh → verifikasi refresh token valid DAN ada di Redis; hapus yang lama,
            buat pasangan token baru (token rotation).
- Logout  → hapus refresh token dari Redis (invalidasi sesi).

Kunci Redis: ``refresh:<user_id>:<refresh_token>``
Dengan pola ini satu pengguna dapat memiliki beberapa sesi aktif sekaligus
(mis. dari beberapa perangkat), dan logout hanya menghapus sesi tertentu.
"""

from __future__ import annotations

import logging
from datetime import timedelta

import redis as redis_lib
from fastapi import APIRouter, Depends, HTTPException, status
from jose import JWTError
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.rbac import get_current_user
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.models.user import User
from app.schemas.auth import (
    ChangePasswordRequest,
    LoginRequest,
    MessageResponse,
    RefreshRequest,
    TokenResponse,
)
from app.schemas.user import UserResponse
from app.services import login_throttle

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["Autentikasi"])


# ---------------------------------------------------------------------------
# Redis helper
# ---------------------------------------------------------------------------

def _get_redis() -> redis_lib.Redis:
    """Buat koneksi Redis dari URL yang dikonfigurasi."""
    return redis_lib.from_url(settings.REDIS_URL, decode_responses=True)


def _redis_refresh_key(user_id: str, refresh_token: str) -> str:
    """Kunci Redis untuk menyimpan sesi refresh token."""
    return f"refresh:{user_id}:{refresh_token}"


def _store_refresh_token(r: redis_lib.Redis, user_id: str, refresh_token: str) -> None:
    """Simpan refresh token di Redis dengan TTL sesuai konfigurasi."""
    ttl = timedelta(days=settings.JWT_REFRESH_TOKEN_EXPIRE_DAYS)
    key = _redis_refresh_key(user_id, refresh_token)
    r.setex(key, int(ttl.total_seconds()), "1")


def _token_exists_in_redis(r: redis_lib.Redis, user_id: str, refresh_token: str) -> bool:
    """Periksa apakah refresh token masih ada di Redis (belum di-logout)."""
    key = _redis_refresh_key(user_id, refresh_token)
    return r.exists(key) == 1


def _delete_refresh_token(r: redis_lib.Redis, user_id: str, refresh_token: str) -> None:
    """Hapus refresh token dari Redis (invalidasi sesi)."""
    key = _redis_refresh_key(user_id, refresh_token)
    r.delete(key)


def _delete_all_user_sessions(r: redis_lib.Redis, user_id: str) -> None:
    """
    Hapus semua sesi refresh token milik pengguna.
    Digunakan saat akun pengguna dihapus/dinonaktifkan dan saat kata sandi diubah.
    """
    pattern = f"refresh:{user_id}:*"
    keys = list(r.scan_iter(pattern))
    if keys:
        r.delete(*keys)


# ---------------------------------------------------------------------------
# DB helper
# ---------------------------------------------------------------------------

def _get_active_user_by_username(db: Session, username: str) -> User | None:
    """Ambil pengguna aktif berdasarkan username, tanpa membedakan huruf besar/kecil."""
    return (
        db.query(User)
        .filter(func.lower(User.username) == username.lower(), User.is_active.is_(True))
        .first()
    )


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Login dengan username dan kata sandi",
    responses={
        # Akun nonaktif juga 401 dengan pesan generik yang sama (tidak membocorkan status akun).
        401: {"description": "Username atau kata sandi tidak valid"},
        422: {"description": "Username lebih dari 100 atau kata sandi lebih dari 128 karakter"},
        429: {"description": "Terlalu banyak percobaan gagal untuk username ini; header Retry-After berisi detik tunggu"},
    },
)
def login(
    body: LoginRequest,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """
    **Autentikasi pengguna.**

    Menerima username dan kata sandi; jika valid mengembalikan access token
    (berumur pendek) dan refresh token (berumur panjang).

    - Requirement 1.1: login dengan username + password yang valid membuat sesi aktif.
    - Username tidak membedakan huruf besar/kecil; spasi di awal/akhir diabaikan.
    - Requirement 1.2: kredensial tidak valid → pesan kesalahan tanpa detail sensitif.
    - Setelah ``LOGIN_MAX_FAILED_ATTEMPTS`` kali gagal, username itu dijawab 429 selama
      ``LOGIN_LOCKOUT_MINUTES`` (app.services.login_throttle).
    """
    # Pesan error generik — tidak mengungkapkan apakah username atau password yang salah
    _INVALID_CREDENTIALS_MSG = "Username atau kata sandi tidak valid"

    try:
        r = _get_redis()
    except Exception as exc:
        logger.error("Redis tidak dapat dihubungi saat login: %s", exc)
        r = None

    # Diperiksa sebelum database dan bcrypt: percobaan yang ditolak tidak membebani server.
    wait = login_throttle.seconds_until_allowed(r, body.username)
    if wait is not None:
        logger.warning("Login ditahan: terlalu banyak percobaan gagal untuk username '%s'", body.username)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Terlalu banyak percobaan login yang gagal. Coba lagi dalam {-(-wait // 60)} menit.",
            headers={"Retry-After": str(wait)},
        )

    user = _get_active_user_by_username(db, body.username)

    if user is None:
        # Username tidak ditemukan ATAU akun tidak aktif — respons sama untuk keduanya
        logger.warning("Login gagal: username '%s' tidak ditemukan atau tidak aktif", body.username)
        login_throttle.record_failure(r, body.username)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=_INVALID_CREDENTIALS_MSG,
        )

    if not verify_password(body.password, user.hashed_password):
        logger.warning("Login gagal: kata sandi salah untuk username '%s'", user.username)
        login_throttle.record_failure(r, body.username)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=_INVALID_CREDENTIALS_MSG,
        )

    user_id = str(user.id)
    access_token = create_access_token(
        user_id=user_id,
        username=user.username,
        role=user.role.value,
    )
    refresh_token = create_refresh_token(user_id=user_id)

    try:
        if r is None:
            raise RuntimeError("Redis tidak tersedia")
        _store_refresh_token(r, user_id, refresh_token)
    except Exception as exc:
        # Redis tidak tersedia — tolak login agar tidak ada sesi tanpa pencatatan
        logger.error("Redis tidak dapat dihubungi saat login: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Layanan sementara tidak tersedia. Silakan coba lagi.",
        ) from exc

    login_throttle.clear(r, body.username)
    logger.info("Login berhasil untuk username '%s' (role: %s)", user.username, user.role.value)

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        token_type="bearer",
        expires_in=settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


@router.post(
    "/refresh",
    response_model=TokenResponse,
    summary="Perbarui access token menggunakan refresh token",
    responses={
        401: {"description": "Refresh token tidak valid atau sudah kedaluwarsa / di-logout"},
    },
)
def refresh(
    body: RefreshRequest,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """
    **Token rotation.**

    Menerima refresh token yang valid; menghapus token lama dari Redis
    dan menerbitkan pasangan token baru.

    - Requirement 1.1: sesi tetap aktif tanpa pengguna harus login ulang.
    - Requirement 1.3: token lama diinvalidasi setelah rotation.
    """
    _INVALID_TOKEN_MSG = "Refresh token tidak valid atau sudah kedaluwarsa"

    # 1. Verifikasi tanda tangan dan expiry JWT
    try:
        token_data = decode_token(body.refresh_token, expected_type="refresh")
    except JWTError as exc:
        logger.warning("Refresh token gagal diverifikasi: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=_INVALID_TOKEN_MSG,
        ) from exc

    user_id = token_data.user_id

    # 2. Periksa apakah token masih ada di Redis (belum di-logout)
    try:
        r = _get_redis()
        if not _token_exists_in_redis(r, user_id, body.refresh_token):
            logger.warning(
                "Refresh token untuk user_id '%s' tidak ditemukan di Redis "
                "(kemungkinan sudah di-logout atau digunakan ulang)",
                user_id,
            )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=_INVALID_TOKEN_MSG,
            )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Redis tidak dapat dihubungi saat refresh: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Layanan sementara tidak tersedia. Silakan coba lagi.",
        ) from exc

    # 3. Muat data pengguna terkini (pastikan masih aktif)
    user = (
        db.query(User)
        .filter(User.id == user_id, User.is_active.is_(True))
        .first()
    )
    if user is None:
        # Pengguna dihapus/dinonaktifkan sejak token diterbitkan
        _delete_all_user_sessions(r, user_id)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Akun tidak lagi aktif",
        )

    # 4. Hapus refresh token lama (token rotation — cegah replay attack)
    _delete_refresh_token(r, user_id, body.refresh_token)

    # 5. Terbitkan pasangan token baru
    new_access_token = create_access_token(
        user_id=user_id,
        username=user.username,
        role=user.role.value,
    )
    new_refresh_token = create_refresh_token(user_id=user_id)
    _store_refresh_token(r, user_id, new_refresh_token)

    logger.info("Token diperbarui untuk user_id '%s'", user_id)

    return TokenResponse(
        access_token=new_access_token,
        refresh_token=new_refresh_token,
        token_type="bearer",
        expires_in=settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


@router.post(
    "/logout",
    response_model=MessageResponse,
    summary="Logout dan invalidasi sesi",
    responses={
        401: {"description": "Refresh token tidak valid"},
    },
)
def logout(
    body: RefreshRequest,
    _db: Session = Depends(get_db),
) -> MessageResponse:
    """
    **Invalidasi sesi.**

    Menghapus refresh token dari Redis sehingga tidak dapat digunakan kembali.
    Access token yang masih berlaku akan kedaluwarsa secara alami sesuai TTL-nya.

    - Requirement 1.3: logout menghapus sesi aktif.
    """
    # Verifikasi tanda tangan JWT (walaupun sudah kedaluwarsa tetap boleh logout)
    try:
        token_data = decode_token(body.refresh_token, expected_type="refresh")
    except JWTError as exc:
        logger.warning("Logout dengan refresh token tidak valid: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token tidak valid",
        ) from exc

    try:
        r = _get_redis()
        _delete_refresh_token(r, token_data.user_id, body.refresh_token)
    except Exception as exc:
        # Tetap kembalikan sukses jika Redis tidak tersedia — tidak mau blokir logout
        logger.error(
            "Redis tidak tersedia saat logout untuk user_id '%s': %s",
            token_data.user_id,
            exc,
        )

    logger.info("Logout berhasil untuk user_id '%s'", token_data.user_id)
    return MessageResponse(message="Berhasil logout. Sesi telah dihapus.")


# ---------------------------------------------------------------------------
# GET /me
# ---------------------------------------------------------------------------

@router.get(
    "/me",
    response_model=UserResponse,
    summary="Data pengguna yang sedang login",
    responses={
        401: {"description": "Token tidak ada, tidak valid, kedaluwarsa, atau akun nonaktif"},
    },
)
def me(user: User = Depends(get_current_user)) -> User:
    """
    **Profil pengguna aktif** (kontrak §3.1).

    Dipakai frontend untuk menentukan menu per peran dan unit Satker. Semua
    peran boleh mengakses. Verifikasi token dan status akun dilakukan oleh
    `get_current_user`; `hashed_password` tidak pernah ikut karena disaring
    oleh `UserResponse`.
    """
    return user


# ---------------------------------------------------------------------------
# POST /change-password
# ---------------------------------------------------------------------------

@router.post(
    "/change-password",
    response_model=TokenResponse,
    summary="Ubah kata sandi pengguna yang sedang login",
    responses={
        400: {"description": "Kata sandi saat ini salah"},
        401: {"description": "Token tidak ada, tidak valid, kedaluwarsa, atau akun nonaktif"},
        422: {"description": "Kata sandi baru tidak memenuhi aturan atau sama dengan yang lama"},
        503: {"description": "Redis tidak tersedia; kata sandi tidak diubah"},
    },
)
def change_password(
    body: ChangePasswordRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TokenResponse:
    """
    **Ubah kata sandi sendiri.** Semua peran boleh mengakses.

    Kata sandi saat ini wajib benar. Setelah berhasil, semua sesi refresh milik
    pengguna dicabut (perangkat lain keluar saat access token-nya kedaluwarsa) dan
    sepasang token baru dikembalikan supaya sesi yang mengubah tetap masuk.
    """
    if not verify_password(body.current_password, user.hashed_password):
        logger.warning("Ubah kata sandi gagal: kata sandi saat ini salah untuk '%s'", user.username)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Kata sandi saat ini salah")
    if verify_password(body.new_password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Kata sandi baru harus berbeda dari kata sandi saat ini",
        )

    user_id = str(user.id)
    access_token = create_access_token(user_id=user_id, username=user.username, role=user.role.value)
    refresh_token = create_refresh_token(user_id=user_id)

    # Sesi dicabut sebelum kata sandi disimpan: bila Redis gagal, tidak ada yang berubah.
    try:
        r = _get_redis()
        _delete_all_user_sessions(r, user_id)
        _store_refresh_token(r, user_id, refresh_token)
    except Exception as exc:
        logger.error("Redis tidak dapat dihubungi saat ubah kata sandi: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Layanan sementara tidak tersedia. Silakan coba lagi.",
        ) from exc

    user.hashed_password = hash_password(body.new_password)
    db.commit()

    logger.info("Kata sandi diubah untuk username '%s'", user.username)
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        token_type="bearer",
        expires_in=settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )
