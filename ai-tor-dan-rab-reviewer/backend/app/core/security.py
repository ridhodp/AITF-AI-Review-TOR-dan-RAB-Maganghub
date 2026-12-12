"""
Layer keamanan: hashing password, pembuatan, dan validasi JWT.

Fungsi-fungsi di sini bersifat stateless (tidak menyentuh DB/Redis).
Penyimpanan dan penghapusan sesi refresh token dikelola di app/api/auth.py
melalui Redis, sehingga invalidasi sesi saat logout dapat dilakukan.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from jose import JWTError, jwt
from passlib.context import CryptContext

from app.core.config import settings

# ---------------------------------------------------------------------------
# Passlib context — gunakan bcrypt sebagai scheme utama
# ---------------------------------------------------------------------------
_pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


# ===========================================================================
# Password utilities
# ===========================================================================

def hash_password(plain_password: str) -> str:
    """
    Kembalikan hash bcrypt dari *plain_password*.

    Contoh::

        hashed = hash_password("rahasia123")
    """
    return _pwd_context.hash(plain_password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """
    Verifikasi *plain_password* terhadap *hashed_password* yang telah disimpan.

    Mengembalikan ``True`` jika cocok, ``False`` jika tidak.
    """
    return _pwd_context.verify(plain_password, hashed_password)


# ===========================================================================
# JWT utilities
# ===========================================================================

# Tipe token — disertakan sebagai klaim "type" di dalam payload
_ACCESS_TOKEN_TYPE = "access"
_REFRESH_TOKEN_TYPE = "refresh"


def _create_token(
    subject: str,
    token_type: str,
    extra_claims: dict[str, Any],
    expire_delta: timedelta,
) -> str:
    """
    Pembantu internal: buat dan tandatangani JWT.

    Parameters
    ----------
    subject:
        Nilai ``sub`` klaim — biasanya UUID pengguna sebagai string.
    token_type:
        Nilai klaim ``type`` (``"access"`` atau ``"refresh"``).
    extra_claims:
        Klaim tambahan yang disertakan di dalam payload (mis. ``role``, ``username``).
    expire_delta:
        Selisih waktu dari sekarang hingga token kedaluwarsa.
    """
    now = datetime.now(tz=timezone.utc)
    expire = now + expire_delta

    payload: dict[str, Any] = {
        "jti": str(uuid4()),
        "sub": subject,
        "type": token_type,
        "iat": now,
        "exp": expire,
        **extra_claims,
    }

    return jwt.encode(
        payload,
        settings.JWT_SECRET,
        algorithm=settings.JWT_ALGORITHM,
    )


def create_access_token(
    user_id: str,
    username: str,
    role: str,
    *,
    expire_minutes: int | None = None,
) -> str:
    """
    Buat JWT access token berumur pendek.

    Parameters
    ----------
    user_id:
        UUID pengguna (sebagai string).
    username:
        Username pengguna — disertakan sebagai klaim untuk kemudahan frontend.
    role:
        Peran pengguna: ``"super_admin"``, ``"rocan"``, atau ``"satker"``.
    expire_minutes:
        Override umur token (default: dari ``JWT_ACCESS_TOKEN_EXPIRE_MINUTES``
        di config).
    """
    minutes = expire_minutes if expire_minutes is not None else settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES
    return _create_token(
        subject=user_id,
        token_type=_ACCESS_TOKEN_TYPE,
        extra_claims={"username": username, "role": role},
        expire_delta=timedelta(minutes=minutes),
    )


def create_refresh_token(
    user_id: str,
    *,
    expire_days: int | None = None,
) -> str:
    """
    Buat JWT refresh token berumur panjang.

    Refresh token **hanya** menyimpan ``sub`` (user_id) dan ``type``.
    Tidak menyertakan peran ataupun username agar sesedikit mungkin data sensitif
    yang ada di token yang berumur panjang.

    Parameters
    ----------
    user_id:
        UUID pengguna (sebagai string).
    expire_days:
        Override umur token (default: dari ``JWT_REFRESH_TOKEN_EXPIRE_DAYS``
        di config).
    """
    days = expire_days if expire_days is not None else settings.JWT_REFRESH_TOKEN_EXPIRE_DAYS
    return _create_token(
        subject=user_id,
        token_type=_REFRESH_TOKEN_TYPE,
        extra_claims={},
        expire_delta=timedelta(days=days),
    )


class TokenData:
    """
    Nilai yang diekstrak dari JWT setelah verifikasi.

    Attributes
    ----------
    user_id : str
        UUID pengguna dari klaim ``sub``.
    token_type : str
        ``"access"`` atau ``"refresh"``.
    username : str | None
        Hanya tersedia di access token.
    role : str | None
        Hanya tersedia di access token.
    """

    __slots__ = ("user_id", "token_type", "username", "role")

    def __init__(
        self,
        user_id: str,
        token_type: str,
        username: str | None = None,
        role: str | None = None,
    ) -> None:
        self.user_id = user_id
        self.token_type = token_type
        self.username = username
        self.role = role


def decode_token(token: str, expected_type: str = _ACCESS_TOKEN_TYPE) -> TokenData:
    """
    Decode dan validasi *token*.

    Raises
    ------
    jose.JWTError
        Jika token tidak valid, kedaluwarsa, atau tipe tidak sesuai.

    Parameters
    ----------
    token:
        JWT string yang akan di-decode.
    expected_type:
        Tipe token yang diharapkan (``"access"`` atau ``"refresh"``).
        Gunakan ``decode_token(token, expected_type="refresh")`` saat
        memproses refresh request.
    """
    payload = jwt.decode(
        token,
        settings.JWT_SECRET,
        algorithms=[settings.JWT_ALGORITHM],
    )

    token_type: str = payload.get("type", "")
    if token_type != expected_type:
        raise JWTError(
            f"Tipe token tidak sesuai: diharapkan '{expected_type}', diterima '{token_type}'"
        )

    user_id: str | None = payload.get("sub")
    if not user_id:
        raise JWTError("Klaim 'sub' tidak ditemukan dalam token")

    return TokenData(
        user_id=user_id,
        token_type=token_type,
        username=payload.get("username"),
        role=payload.get("role"),
    )
