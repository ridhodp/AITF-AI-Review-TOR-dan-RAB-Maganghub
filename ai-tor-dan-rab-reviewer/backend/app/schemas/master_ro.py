"""Schema Master RO: dropdown pengajuan dan kelola baris oleh ROCAN (kontrak §3.3)."""
from datetime import datetime
from uuid import UUID

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.input_validation import contains_control_chars


class CodeLabel(BaseModel):
    code: str
    name: str


class CodeLabelInput(BaseModel):
    """Kode dan nama diisi terpisah; spasi di awal/akhir dibuang."""

    code: str = Field(min_length=1, max_length=50)
    name: str = Field(min_length=1, max_length=500)

    @field_validator("code", "name", mode="before")
    @classmethod
    def strip(cls, value):
        if isinstance(value, str) and contains_control_chars(value):
            raise ValueError("mengandung karakter kontrol")
        return value.strip() if isinstance(value, str) else value


class FiscalYearOption(BaseModel):
    fiscal_year: int
    active_row_count: int
    row_count: int = Field(description="Jumlah semua baris tahun ini, termasuk yang tersembunyi")


class MasterRORowResponse(BaseModel):
    """Satu RO lengkap. ``id`` dipakai sebagai ``master_ro_row_id`` saat pengajuan."""

    id: UUID
    fiscal_year: int
    program: CodeLabel
    activity: CodeLabel
    kro: CodeLabel
    ro: CodeLabel
    unit_eselon1: CodeLabel
    unit_eselon2: CodeLabel


class MasterRORowAdmin(MasterRORowResponse):
    """Tampilan kelola ROCAN: termasuk baris tersembunyi dan apakah sudah dipakai."""

    is_active: bool
    in_use: bool = Field(description="Sudah dipakai pengajuan; tidak bisa diubah atau dihapus, hanya dinonaktifkan")
    created_by: UUID | None
    created_by_username: str | None = Field(None, description="Username yang menambah baris; kosong bila akunnya sudah dihapus atau barisnya diimpor")
    created_at: datetime
    updated_at: datetime


class UnitRef(BaseModel):
    """Satu satuan kerja, dirujuk lewat pasangan kode; nama diambil dari daftar satuan kerja."""

    unit_eselon1_code: str = Field(min_length=1, max_length=50)
    unit_eselon2_code: str = Field(min_length=1, max_length=50)

    @field_validator("unit_eselon1_code", "unit_eselon2_code", mode="before")
    @classmethod
    def strip_unit_code(cls, value):
        if isinstance(value, str) and contains_control_chars(value):
            raise ValueError("kode unit mengandung karakter kontrol")
        return value.strip() if isinstance(value, str) else value


class MasterROBase(BaseModel):
    fiscal_year: int = Field(ge=2000, le=2100)
    program: CodeLabelInput
    activity: CodeLabelInput
    kro: CodeLabelInput
    ro: CodeLabelInput


class MasterRORowInput(MasterROBase, UnitRef):
    """Satu baris RO untuk satu satuan kerja (ubah baris)."""


class MasterRORowCreate(MasterROBase):
    """Satu RO untuk satu atau lebih satuan kerja; jadi satu baris per satuan kerja."""

    units: list[UnitRef] = Field(min_length=1, max_length=100)


class BulkActiveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    active: bool = Field(description="true: tampilkan semua baris; false: sembunyikan semua baris")
    fiscal_year: int | None = Field(default=None, ge=2000, le=2100, description="Kosong = semua tahun anggaran")


class BulkActiveResult(BaseModel):
    active: bool
    fiscal_year: int | None
    changed: int = Field(description="Jumlah baris yang statusnya berubah; baris yang sudah sesuai tidak dihitung")
    active_row_count: int = Field(description="Jumlah baris aktif sesudah perubahan (pada cakupan yang sama)")
    total_row_count: int = Field(description="Jumlah seluruh baris pada cakupan yang sama")


class ActivateYearResult(BaseModel):
    fiscal_year: int
    activated: int = Field(description="Jumlah baris yang baru diaktifkan")
    active_row_count: int


class StructureNode(BaseModel):
    """Satu Program, Kegiatan, KRO, atau RO dalam setahun; ``row_count``: jumlah baris (satuan kerja) di bawahnya."""

    code: str
    name: str
    row_count: int
    children: list["StructureNode"]


_DEPTH = {"program": 1, "activity": 2, "kro": 3, "ro": 4}


class StructureChange(CodeLabelInput):
    """Ganti kode dan/atau nama satu Program/Kegiatan/KRO/RO untuk semua barisnya dalam setahun.

    ``path``: kode lama dari Program sampai tingkat yang diubah, mis. ``["059.GH", "4511", "PBM"]`` untuk KRO PBM.
    """

    model_config = ConfigDict(extra="forbid")

    fiscal_year: int = Field(ge=2000, le=2100)
    level: Literal["program", "activity", "kro", "ro"]
    path: list[str] = Field(min_length=1, max_length=4)

    @model_validator(mode="after")
    def path_reaches_level(self):
        if len(self.path) != _DEPTH[self.level]:
            raise ValueError("path harus berisi kode dari Program sampai tingkat yang diubah")
        return self


class StructureChangeResult(BaseModel):
    changed: int = Field(description="Jumlah baris yang berubah")
