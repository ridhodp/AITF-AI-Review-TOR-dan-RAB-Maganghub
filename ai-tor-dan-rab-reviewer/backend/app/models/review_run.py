"""ORM models untuk pipeline review: ReviewRun, PipelineStage, ExtractionResult."""

from typing import TYPE_CHECKING
import enum
from datetime import datetime

import uuid as _uuid

from sqlalchemy import DateTime, Enum, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, enum_values

if TYPE_CHECKING:  # hanya untuk pemeriksa tipe; SQLAlchemy menyelesaikan nama relasi saat runtime
    from app.models.checklist_version import ChecklistVersion
    from app.models.hasil_review import HasilReview
    from app.models.review_request import ReviewRequest
    from app.models.user import User


class PipelineStageEnum(str, enum.Enum):
    EXTRACTION = "extraction"
    FORMAT_CHECK = "format_check"
    SECTIONING = "sectioning"
    REFERENCE_TABLE_CHECK = "reference_table_check"
    RETRIEVAL = "retrieval"
    SUBSTANCE_ASSESSMENT = "substance_assessment"
    CATEGORIZATION = "categorization"
    AGGREGATION = "aggregation"


class PipelineStageStatus(str, enum.Enum):
    MENUNGGU = "menunggu"
    BERJALAN = "berjalan"
    SELESAI = "selesai"
    GAGAL = "gagal"
    DILEWATI = "dilewati"


class ExtractionKind(str, enum.Enum):
    TOR = "tor"
    RAB = "rab"
    FORMAT_CHECK = "format_check"


class ReviewRun(Base):
    """
    Satu eksekusi pipeline review untuk satu ReviewRequest.
    Beberapa run bisa ada untuk satu request (via retry-review dari status gagal).
    """

    __tablename__ = "review_runs"

    id: Mapped[_uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid.uuid4)
    review_request_id: Mapped[_uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("review_requests.id", ondelete="CASCADE"), nullable=False, index=True)
    checklist_version_id: Mapped[_uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("checklist_versions.id", ondelete="RESTRICT"), nullable=False)

    # Jalur ekstraksi yang dilaporkan modul Tim 1 (informatif)
    extraction_path: Mapped[str | None] = mapped_column(String(20), nullable=True, comment="team1 | docling_fallback")

    # Provenance: versi semua komponen yang dipakai dalam run ini (PRD FR-PIPE-07)
    provenance: Mapped[dict | None] = mapped_column(
        JSONB, nullable=True,
        comment="extraction_schema_version, lapis_a_ruleset_version, reference_table_versions[], llm_model, embedding_model, prompt_version"
    )

    # Siapa yang memicu — null bila otomatis dari submit, terisi bila ROCAN retry-review
    started_by: Mapped[_uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    review_request: Mapped["ReviewRequest"] = relationship("ReviewRequest", back_populates="review_runs", foreign_keys=[review_request_id])
    checklist_version: Mapped["ChecklistVersion"] = relationship("ChecklistVersion", foreign_keys=[checklist_version_id])
    starter: Mapped["User | None"] = relationship("User", back_populates="review_runs_started", foreign_keys=[started_by])
    stages: Mapped[list["PipelineStage"]] = relationship("PipelineStage", back_populates="run", cascade="all, delete-orphan", order_by="PipelineStage.stage")
    extraction_results: Mapped[list["ExtractionResult"]] = relationship("ExtractionResult", back_populates="run", cascade="all, delete-orphan")
    hasil_review: Mapped["HasilReview | None"] = relationship("HasilReview", back_populates="run", uselist=False)

    def __repr__(self) -> str:
        return f"<ReviewRun id={self.id} review_request_id={self.review_request_id}>"


class PipelineStage(Base):
    """Status dan log setiap tahap pipeline dalam satu ReviewRun."""

    __tablename__ = "pipeline_stages"

    id: Mapped[_uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid.uuid4)
    run_id: Mapped[_uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("review_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    stage: Mapped[PipelineStageEnum] = mapped_column(
        Enum(PipelineStageEnum, name="pipeline_stage_enum", create_constraint=True, values_callable=enum_values), nullable=False
    )
    status: Mapped[PipelineStageStatus] = mapped_column(
        Enum(PipelineStageStatus, name="pipeline_stage_status_enum", create_constraint=True, values_callable=enum_values),
        nullable=False, default=PipelineStageStatus.MENUNGGU, server_default="menunggu"
    )
    message: Mapped[str | None] = mapped_column(Text, nullable=True, comment="Pesan aman — tidak memuat stack trace atau data sensitif")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    run: Mapped["ReviewRun"] = relationship("ReviewRun", back_populates="stages")

    def __repr__(self) -> str:
        return f"<PipelineStage stage={self.stage.value!r} status={self.status.value!r}>"


class ExtractionResult(Base):
    """Hasil ekstraksi TOR, RAB, atau format_check dari modul Tim 1."""

    __tablename__ = "extraction_results"

    id: Mapped[_uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid.uuid4)
    run_id: Mapped[_uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("review_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    kind: Mapped[ExtractionKind] = mapped_column(
        Enum(ExtractionKind, name="extraction_kind_enum", create_constraint=True, values_callable=enum_values), nullable=False
    )
    schema_version: Mapped[str] = mapped_column(String(20), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)

    # Relationships
    run: Mapped["ReviewRun"] = relationship("ReviewRun", back_populates="extraction_results")

    def __repr__(self) -> str:
        return f"<ExtractionResult kind={self.kind.value!r} schema_version={self.schema_version!r}>"
