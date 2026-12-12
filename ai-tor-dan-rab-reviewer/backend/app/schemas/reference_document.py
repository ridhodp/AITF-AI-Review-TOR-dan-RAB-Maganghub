"""Pydantic schema for ReferenceDocument (contract §3.8)."""
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.input_validation import contains_control_chars
from app.models.reference_document import ReferenceDocumentStatus, ReferenceDocumentValidity


class ReferenceDocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    doc_type: str
    number: str | None
    effective_year: int | None
    validity: ReferenceDocumentValidity
    filename: str
    sha256: str
    status: ReferenceDocumentStatus
    chunks_count: int
    error_message: str | None
    needs_reingest: bool
    uploaded_by: UUID
    uploaded_at: datetime
    processed_at: datetime | None


class ReferenceDocumentPublic(BaseModel):
    """Dokumen acuan untuk dibaca Satuan Kerja: hanya yang perlu diketahui, tanpa isian pemrosesan atau pengunggah."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    doc_type: str
    number: str | None
    effective_year: int | None
    validity: ReferenceDocumentValidity
    uploaded_at: datetime


class ReferenceDocumentUpdate(BaseModel):
    """Metadata dokumen; `number` dan `effective_year` boleh null untuk mengosongkan."""

    model_config = ConfigDict(str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=500)
    doc_type: str
    validity: ReferenceDocumentValidity
    number: str | None = Field(default=None, max_length=255)
    effective_year: int | None = Field(default=None, ge=1945, le=2100)

    @field_validator("title", "number")
    @classmethod
    def validate_metadata_text(cls, value: str | None) -> str | None:
        if value is not None and contains_control_chars(value):
            raise ValueError("mengandung karakter kontrol")
        return value
