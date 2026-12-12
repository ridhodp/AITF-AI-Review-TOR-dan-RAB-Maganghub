"""Schema hasil review, verifikasi, dan finalisasi (kontrak §3.6).

``hasil_ai`` dan item ``hasil_final`` dikirim apa adanya (JSON) karena bentuknya
ditulis pipeline. Validasi ketat hanya untuk input yang datang dari ROCAN.
"""
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.hasil_review import FinalDecision
from app.schemas.category import CategoryCode

ResultStatus = Literal["Sesuai", "Tidak Sesuai atau perlu revisi", "Terjadi Kesalahan pada proses"]
ERROR_STATUS = "Terjadi Kesalahan pada proses"
# Penilaian ROCAN hanya dua: "Terjadi Kesalahan" adalah hasil proses AI, bukan penilaian manusia.
RocanStatus = Literal["Sesuai", "Tidak Sesuai atau perlu revisi"]


class ResultItemEdit(BaseModel):
    """Penilaian ROCAN untuk satu item. Tulisan AI (penjelasan, saran, bukti) tidak bisa diubah.

    - ``status`` dikirim = item dinilai ROCAN (``checked``), walau sama dengan hasil AI.
    - ``rocan_note`` = catatan ROCAN, terpisah dari tulisan AI; kosong/``null`` menghapusnya.
    """

    model_config = ConfigDict(extra="forbid")

    item_id: UUID
    status: RocanStatus | None = None
    rocan_note: str | None = Field(default=None, max_length=5000)

    @field_validator("rocan_note")
    @classmethod
    def strip_note(cls, value: str | None) -> str | None:
        value = value.strip() if value else None
        return value or None

    @model_validator(mode="after")
    def require_a_field(self):
        if "status" in self.model_fields_set and self.status is None:
            raise ValueError("status tidak boleh null; hilangkan field bila tidak diubah")
        if not self.model_fields_set & {"status", "rocan_note"}:
            raise ValueError("Kirim status atau rocan_note untuk item ini")
        return self


class ResultFinalUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_revision: int = Field(ge=0)
    items: list[ResultItemEdit] = Field(default_factory=list)
    final_category: CategoryCode | None = None
    category_note: str | None = Field(default=None, max_length=5000, description="Catatan ROCAN untuk kategori final; kosong = hapus")

    @field_validator("category_note")
    @classmethod
    def strip_category_note(cls, value: str | None) -> str | None:
        return value.strip() if value else value

    @model_validator(mode="after")
    def require_change_and_unique_items(self):
        if not self.items and self.final_category is None and "category_note" not in self.model_fields_set:
            raise ValueError("Tidak ada perubahan: isi items, final_category, atau category_note")
        ids = [item.item_id for item in self.items]
        if len(ids) != len(set(ids)):
            raise ValueError("item_id tidak boleh dikirim lebih dari sekali")
        return self


class FinalizeRequest(BaseModel):
    """Keputusan akhir ROCAN. Catatan opsional disimpan di riwayat."""

    model_config = ConfigDict(extra="forbid")

    decision: FinalDecision
    # Kosong: kategori final yang ditetapkan saat verifikasi (hasil_final) yang dipakai.
    final_category: CategoryCode | None = None
    note: str | None = Field(default=None, max_length=5000)

    @field_validator("note")
    @classmethod
    def strip_note(cls, value: str | None) -> str | None:
        value = value.strip() if value else None
        return value or None


class HasilFinal(BaseModel):
    items: list[dict[str, Any]]
    final_category: CategoryCode | None
    category_note: str | None = None
    revision: int
    updated_by: UUID | None
    updated_at: datetime | None


class ReviewResultResponse(BaseModel):
    """Tampilan ROCAN: hasil AI dan hasil final berdampingan."""

    review_request_id: UUID
    run_id: UUID
    checklist_version_id: UUID
    extraction_path: str | None
    provenance: dict[str, Any] | None
    hasil_ai: dict[str, Any] | None
    hasil_final: HasilFinal
    decision: FinalDecision | None
    finalized_at: datetime | None
    finalization_note: str | None = None


class SatkerResultResponse(BaseModel):
    """Tampilan Satker, tanpa ``hasil_ai`` dan ``provenance``.

    ``verified = False``: ROCAN belum memfinalisasi; ``hasil_final`` berisi hasil AI apa adanya
    (tanpa kategori final), ``decision`` dan ``finalized_at`` kosong (PRD K-32).
    """

    review_request_id: UUID
    verified: bool
    hasil_final: HasilFinal
    decision: FinalDecision | None
    finalized_at: datetime | None
    finalization_note: str | None = None
    # Rekomendasi kategori AI untuk Satker: kategori usulan, rekomendasi, status, penjelasan, dan bukti (tanpa jejak
    # pemeriksaan per kategori). ``None`` bila hasil tidak memuat kategorisasi.
    ai_category: dict[str, Any] | None = None


class ResultEditEntry(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    revision: int
    item_id: UUID | None
    field: str
    old: Any = Field(validation_alias="old_value")
    new: Any = Field(validation_alias="new_value")
    change_reason: str | None
    changed_by: UUID
    changed_at: datetime
