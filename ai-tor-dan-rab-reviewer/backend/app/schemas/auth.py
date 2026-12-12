"""
Pydantic schemas untuk autentikasi dan token.
Digunakan oleh endpoint /api/v1/auth/login, /api/v1/auth/refresh, /api/v1/auth/logout,
/api/v1/auth/change-password.
"""

from typing import Annotated

from pydantic import BaseModel, BeforeValidator, Field

from app.schemas.user import strip_username


# ---------------------------------------------------------------------------
# Request schemas
# ---------------------------------------------------------------------------

class LoginRequest(BaseModel):
    """Payload login: username dan kata sandi.

    Format username sengaja **tidak** divalidasi di sini: username yang salah format
    cukup dijawab 401 generik, agar aturan akun tidak terbaca dari pesan error.
    Spasi di awal/akhir dibuang; kata sandi tidak diubah sama sekali.
    """

    username: Annotated[str, BeforeValidator(strip_username)] = Field(
        ...,
        min_length=1,
        max_length=100,
        description="Username (huruf dan angka); tidak membedakan huruf besar/kecil",
        examples=["rocan01"],
    )
    password: str = Field(
        ...,
        min_length=1,
        # Sama dengan batas saat membuat/mengganti kata sandi; input lebih panjang tidak mungkin benar.
        max_length=128,
        description="Kata sandi pengguna (plaintext; akan diverifikasi dengan bcrypt), maks. 128 karakter",
    )


class RefreshRequest(BaseModel):
    """Payload refresh token: kirimkan refresh token yang masih valid."""

    refresh_token: str = Field(
        ...,
        description="Refresh token yang diterima saat login",
    )


class ChangePasswordRequest(BaseModel):
    """Payload ubah kata sandi oleh pengguna sendiri.

    Aturan panjang kata sandi baru sama dengan `UserCreate` (8–128 karakter).
    Kata sandi tidak di-strip.
    """

    current_password: str = Field(..., min_length=1, description="Kata sandi yang sedang dipakai")
    new_password: str = Field(..., min_length=8, max_length=128, description="Kata sandi baru, 8–128 karakter")


# ---------------------------------------------------------------------------
# Response schemas
# ---------------------------------------------------------------------------

class TokenResponse(BaseModel):
    """Respons token setelah login atau refresh berhasil."""

    access_token: str = Field(..., description="JWT access token (short-lived)")
    refresh_token: str = Field(..., description="JWT refresh token (long-lived, tersimpan di Redis)")
    token_type: str = Field(default="bearer", description="Tipe token OAuth2")
    expires_in: int = Field(
        ...,
        description="Umur access token dalam detik",
    )


class MessageResponse(BaseModel):
    """Respons generik berisi pesan teks."""

    message: str
