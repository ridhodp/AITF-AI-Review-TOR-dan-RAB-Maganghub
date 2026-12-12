"""Schema kategori RO untuk Screening 2 (kontrak 3.7.2).

Isian mengikuti baris kategori di prompt Screening 2 adapter Tim B: ``<nama>: <ciri>. Contoh: <contoh>``, ditambah
jenis dokumen acuan yang dicari dan penjelasan untuk Satker (tidak dibaca AI).
"""
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.core.input_validation import contains_control_chars
from app.services.ingestion_data_acuan.categories import VALID_CATEGORIES

CATEGORY_PATTERN = r"^K[1-9][0-9]{0,8}$"
CategoryCode = Annotated[str, StringConstraints(pattern=CATEGORY_PATTERN, max_length=10)]
Trait = Annotated[str, StringConstraints(max_length=2000)]


def _clean(value: str | None) -> str | None:
    value = value.strip() if value else None
    if value and contains_control_chars(value):
        raise ValueError("mengandung karakter kontrol")
    return value or None


class CategoryUpdate(BaseModel):
    """Isian kategori yang bisa diubah ROCAN; kode tetap."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=255)
    # Penjelasan untuk Satuan Kerja saat memilih kategori; tidak dibaca AI.
    description: str = Field(default="", max_length=10000)
    # Ciri yang dicari AI di TOR, satu per isian.
    traits: list[Trait] = Field(default_factory=list, max_length=50)
    # Contoh RO kategori ini (opsional).
    example: str = Field(default="", max_length=2000)
    # Jenis dokumen acuan yang dicari sebagai pembanding (kunci ``DOC_ACUAN_CATEGORIES``); kosong = tanpa dokumen acuan.
    reference_types: list[str] = Field(default_factory=list)

    @field_validator("traits")
    @classmethod
    def clean_traits(cls, value: list[str]) -> list[str]:
        cleaned = [_clean(trait) for trait in value]
        if any(trait is None for trait in cleaned):
            raise ValueError("Ciri tidak boleh kosong")
        return list(dict.fromkeys(cleaned))

    @field_validator("reference_types")
    @classmethod
    def known_reference_types(cls, value: list[str]) -> list[str]:
        unknown = sorted(set(value) - set(VALID_CATEGORIES))
        if unknown:
            raise ValueError(f"Jenis dokumen acuan tidak dikenal: {', '.join(unknown)}")
        return list(dict.fromkeys(value))

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        cleaned = _clean(value)
        if not cleaned:
            raise ValueError("wajib diisi")
        return cleaned

    @field_validator("description", "example")
    @classmethod
    def strip_text(cls, value: str) -> str:
        return _clean(value) or ""


class CategoryStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_active: bool


class CategoryOrder(BaseModel):
    """Urutan baru kategori selain kategori cadangan, dari nomor terkecil."""

    model_config = ConfigDict(extra="forbid")

    codes: list[CategoryCode] = Field(min_length=1, max_length=1000)


class CategoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: CategoryCode
    display_code: CategoryCode
    is_fallback: bool
    name: str
    description: str
    traits: list[str] = Field(default_factory=list)
    example: str = ""
    reference_types: list[str] = Field(default_factory=list)
    is_active: bool
    updated_at: datetime
