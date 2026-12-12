"""Pydantic schemas for user management."""

import re
from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, model_validator
from pydantic_core import PydanticCustomError

from app.models.user import UserRole

USERNAME_RULE = "Username hanya boleh huruf dan angka (3–30 karakter)"
_USERNAME_RE = re.compile(r"[A-Za-z0-9]{3,30}")


def strip_username(value):
    """Spasi di awal/akhir hampir selalu tidak sengaja (salin-tempel, keyboard HP)."""
    return value.strip() if isinstance(value, str) else value


def _check_username(value: str) -> str:
    # PydanticCustomError agar pesan tampil tanpa awalan "Value error, " di frontend.
    if not _USERNAME_RE.fullmatch(value):
        raise PydanticCustomError("username_format", USERNAME_RULE)
    return value


# Huruf dan angka saja, 3–30 karakter. Disimpan sesuai ketikan; keunikan dan login
# tidak membedakan huruf besar/kecil (lihat index lower(username) di model).
Username = Annotated[str, BeforeValidator(strip_username), AfterValidator(_check_username)]


class UserCreate(BaseModel):
    username: Username
    password: str = Field(min_length=8, max_length=128)
    role: UserRole
    # Required for role=satker; optional otherwise
    unit_eselon1_code: str | None = Field(default=None, max_length=50)
    unit_eselon1_name: str | None = Field(default=None, max_length=255)
    unit_eselon2_code: str | None = Field(default=None, max_length=50)
    unit_eselon2_name: str | None = Field(default=None, max_length=255)


class UserUpdate(BaseModel):
    username: Username | None = None
    password: str | None = Field(default=None, min_length=8, max_length=128)
    role: UserRole | None = None
    is_active: bool | None = None
    unit_eselon1_code: str | None = Field(default=None, max_length=50)
    unit_eselon1_name: str | None = Field(default=None, max_length=255)
    unit_eselon2_code: str | None = Field(default=None, max_length=50)
    unit_eselon2_name: str | None = Field(default=None, max_length=255)

    @model_validator(mode="after")
    def reject_null_for_required_fields(self):
        # ``None`` sebagai default berarti "tidak diubah". ``null`` yang dikirim
        # eksplisit untuk kolom wajib bukan berarti "kosongkan", jadi ditolak di sini.
        # Field unit boleh null (dikosongkan; unit divalidasi per peran).
        for field in ("username", "password", "role", "is_active"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} tidak boleh null; hilangkan field bila tidak diubah")
        return self


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    username: str
    role: UserRole
    is_active: bool
    unit_eselon1_code: str | None = None
    unit_eselon1_name: str | None = None
    unit_eselon2_code: str | None = None
    unit_eselon2_name: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
