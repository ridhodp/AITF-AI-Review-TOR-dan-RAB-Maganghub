"""Pydantic schemas draf pengajuan Satker."""
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel

from app.schemas.category import CategoryCode


class DraftHierarchy(BaseModel):
    """Kode hierarki untuk mengisi ulang pilihan bertingkat (draf baru) atau label draf revisi."""

    program_code: str
    activity_code: str
    kro_code: str
    ro_code: str
    ro_name: str


class ReviewRequestDraftResponse(BaseModel):
    id: UUID
    # Terisi = draf revisi dari versi ini; isian kosong ikut versi induk.
    parent_request_id: UUID | None
    parent_version_number: int | None
    parent_title: str | None
    master_ro_row_id: UUID | None
    fiscal_year: int | None
    hierarchy: DraftHierarchy | None
    title: str | None
    description: str | None
    proposal_category: CategoryCode | None
    # Storage key tidak pernah dikirim ke client.
    tor_filename: str | None
    tor_size_bytes: int | None
    rab_filename: str | None
    rab_size_bytes: int | None
    created_at: datetime
    updated_at: datetime
