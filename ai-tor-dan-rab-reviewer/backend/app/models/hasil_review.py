"""ORM models untuk hasil review: HasilReview (immutable AI + editable final) dan audit trail."""

from typing import TYPE_CHECKING
import enum
from datetime import datetime

import uuid as _uuid

from sqlalchemy import DateTime, Enum, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, enum_values

if TYPE_CHECKING:  # hanya untuk pemeriksa tipe; SQLAlchemy menyelesaikan nama relasi saat runtime
    from app.models.review_request import ReviewRequest
    from app.models.review_run import ReviewRun
    from app.models.user import User


class FinalDecision(str, enum.Enum):
    SELESAI_REVISI = "selesai_revisi"
    SELESAI_DISETUJUI = "selesai_disetujui"


class FinalCategory(str, enum.Enum):
    K1 = "K1"
    K2 = "K2"
    K3 = "K3"
    K4 = "K4"


class HasilReview(Base):
    """
    Hasil review untuk satu ReviewRequest.
    hasil_ai adalah output asli pipeline — immutable setelah disimpan (Property 1).
    hasil_final adalah salinan yang dapat diedit ROCAN sebelum finalisasi.
    Satker hanya melihat hasil_final setelah ROCAN finalize (PRD FR-VER-03).
    """

    __tablename__ = "hasil_reviews"
    # Satu review request punya tepat satu hasil review. Ditulis sebagai constraint
    # + index biasa (bukan unique index) agar sama dengan migration 0001.
    __table_args__ = (UniqueConstraint("review_request_id"),)

    id: Mapped[_uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid.uuid4)

    # Satu hasil per request (1-ke-1)
    review_request_id: Mapped[_uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("review_requests.id", ondelete="CASCADE"), nullable=False, index=True)
    run_id: Mapped[_uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("review_runs.id", ondelete="RESTRICT"), nullable=False)

    # Hasil AI — immutable setelah disimpan (Property 1)
    hasil_ai: Mapped[dict | None] = mapped_column(JSONB, nullable=True, comment="Output pipeline AI — TIDAK BOLEH diubah setelah tersimpan")

    # Hasil Final — salinan hasil_ai yang dapat diedit ROCAN
    hasil_final: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    final_revision: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0", comment="Nomor revisi; bertambah setiap ROCAN menyimpan perubahan (optimistic concurrency)")

    # Keputusan finalisasi ROCAN
    final_category: Mapped[str | None] = mapped_column(
        String(10), ForeignKey("categories.code", name="fk_hasil_reviews_final_category"), nullable=True
    )
    decision: Mapped[FinalDecision | None] = mapped_column(
        Enum(FinalDecision, name="final_decision_enum", create_constraint=True, values_callable=enum_values), nullable=True
    )
    finalized_by: Mapped[_uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    finalized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    review_request: Mapped["ReviewRequest"] = relationship("ReviewRequest", back_populates="hasil_review")
    run: Mapped["ReviewRun"] = relationship("ReviewRun", back_populates="hasil_review")
    finalizer: Mapped["User | None"] = relationship("User", back_populates="hasil_reviews_finalized", foreign_keys=[finalized_by])
    edit_history: Mapped[list["HasilFinalEdit"]] = relationship("HasilFinalEdit", back_populates="hasil_review", cascade="all, delete-orphan", order_by="HasilFinalEdit.changed_at")

    def __repr__(self) -> str:
        return f"<HasilReview review_request_id={self.review_request_id} decision={self.decision}>"


class HasilFinalEdit(Base):
    """Riwayat setiap perubahan pada hasil_final — immutable audit trail (PRD FR-VER-01)."""

    __tablename__ = "hasil_final_edits"

    id: Mapped[_uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid.uuid4)
    hasil_review_id: Mapped[_uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("hasil_reviews.id", ondelete="CASCADE"), nullable=False, index=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    item_id: Mapped[_uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    field: Mapped[str] = mapped_column(String(100), nullable=False)
    old_value: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    new_value: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    change_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    changed_by: Mapped[_uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    # Relationships
    hasil_review: Mapped["HasilReview"] = relationship("HasilReview", back_populates="edit_history")

    def __repr__(self) -> str:
        return f"<HasilFinalEdit hasil_review_id={self.hasil_review_id} revision={self.revision} field={self.field!r}>"
