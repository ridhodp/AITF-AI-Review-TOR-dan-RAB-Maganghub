"""Schema unit kerja (Eselon I) dan satuan kerja (Eselon II)."""
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.input_validation import contains_control_chars


class _UnitFields(BaseModel):
    """Spasi di awal/akhir dibuang."""

    code: str = Field(min_length=1, max_length=50)
    name: str = Field(min_length=1, max_length=255)

    @field_validator("code", "name", mode="before")
    @classmethod
    def strip(cls, value):
        if isinstance(value, str) and contains_control_chars(value):
            raise ValueError("mengandung karakter kontrol")
        return value.strip() if isinstance(value, str) else value


class UnitInput(_UnitFields):
    code: str = Field(pattern=r"^[0-9]{2}$", description="Dua digit, misalnya 01")


class Eselon2Fields(_UnitFields):
    code: str = Field(pattern=r"^[0-9]{2}(\.[0-9]{2})?$", description="Kode RENJA atau kode lengkap, misalnya 02 atau 01.02")


class Eselon2Input(Eselon2Fields):
    eselon1_id: UUID


class Eselon2Response(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    eselon1_id: UUID
    code: str
    name: str


class Eselon1Response(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    code: str
    name: str
    eselon2: list[Eselon2Response] = Field(description="Satuan kerja di bawahnya, urut kode")
