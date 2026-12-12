"""ORM model draf pengajuan Satker: pengajuan baru atau revisi yang belum dikirim.

Terpisah dari ``review_requests`` agar status, dashboard, dan halaman ROCAN tidak melihat draf. Semua isian boleh
kosong; kelengkapan diperiksa saat draf dikirim, dengan aturan yang sama seperti "Kirim pengajuan"/"Kirim revisi".
"""

import uuid as _uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.master_ro import MasterRORow
    from app.models.review_request import ReviewRequest


class ReviewRequestDraft(Base):
    __tablename__ = "review_request_drafts"

    id: Mapped[_uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid.uuid4)
    satker_id: Mapped[_uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)

    # Terisi = draf revisi dari versi ini (satu draf per versi); hierarki dan tahun ikut versi induk.
    parent_request_id: Mapped[_uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("review_requests.id", ondelete="CASCADE"), nullable=True, unique=True
    )

    # Hanya untuk draf pengajuan baru.
    master_ro_row_id: Mapped[_uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("master_ro_rows.id", ondelete="SET NULL"), nullable=True
    )
    fiscal_year: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Kosong pada draf revisi = ikut versi induk.
    title: Mapped[str | None] = mapped_column(String(500), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    proposal_category: Mapped[str | None] = mapped_column(
        String(10), ForeignKey("categories.code", name="fk_review_request_drafts_proposal_category"), nullable=True
    )

    tor_storage_key: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    tor_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    tor_filename: Mapped[str | None] = mapped_column(String(500), nullable=True)
    tor_size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rab_storage_key: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    rab_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    rab_filename: Mapped[str | None] = mapped_column(String(500), nullable=True)
    rab_size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())

    parent_request: Mapped["ReviewRequest | None"] = relationship("ReviewRequest", back_populates="revision_draft", foreign_keys=[parent_request_id])
    master_ro_row: Mapped["MasterRORow | None"] = relationship("MasterRORow", foreign_keys=[master_ro_row_id])

    def __repr__(self) -> str:
        return f"<ReviewRequestDraft id={self.id} parent={self.parent_request_id}>"
