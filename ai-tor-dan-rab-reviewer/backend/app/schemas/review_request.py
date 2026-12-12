"""Pydantic schemas for ReviewRequest (PRD v2)."""
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.models.review_request import ReviewRequestStatus
from app.schemas.category import CategoryCode
from app.models.review_run import PipelineStageEnum, PipelineStageStatus


class ReviewRequestResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    satker_id: UUID
    master_ro_row_id: UUID
    fiscal_year: int
    title: str
    description: str
    proposal_category: CategoryCode
    # Snapshot of hierarchy and unit at submission time (immutable)
    hierarchy_snapshot: dict
    # Nomor tampilan dan nama kategori saat diajukan: {kode: {display_code, name}}.
    category_snapshot: dict[str, dict[str, str]] = {}
    # File metadata (storage keys are never exposed to clients)
    tor_filename: str
    tor_size_bytes: int
    tor_sha256: str
    rab_filename: str
    rab_size_bytes: int
    rab_sha256: str
    status: ReviewRequestStatus
    # Diverifikasi ROCAN tanpa AI karena review AI gagal; label "Tanpa AI" di samping status.
    verified_without_ai: bool
    version_number: int
    extraction_path: str | None
    parent_request_id: UUID | None
    resubmission_count: int
    submitted_at: datetime
    updated_at: datetime


class RetryReviewResponse(BaseModel):
    """Respons ``POST /review-requests/{id}/retry-review`` (kontrak §3.5)."""

    review_request_id: UUID
    run_id: UUID
    status: ReviewRequestStatus
    started_at: datetime


class StageProgress(BaseModel):
    stage: PipelineStageEnum
    status: PipelineStageStatus
    started_at: datetime | None
    finished_at: datetime | None
    message: str | None


class ProgressResponse(BaseModel):
    """Kemajuan run terakhir. Tanpa persentase dan hasil per item (PRD FR-PIPE-05)."""

    review_request_id: UUID
    run_id: UUID | None
    request_status: ReviewRequestStatus
    extraction_path: str | None
    stages: list[StageProgress]
    started_at: datetime | None
    updated_at: datetime
