"""ORM model untuk entitas REVIEW_REQUEST (PRD v2)."""

from typing import TYPE_CHECKING
import enum
from datetime import datetime

import uuid as _uuid

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Integer, String, Text, false as sa_false, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, enum_values

if TYPE_CHECKING:  # hanya untuk pemeriksa tipe; SQLAlchemy menyelesaikan nama relasi saat runtime
    from app.models.hasil_review import HasilReview
    from app.models.master_ro import MasterRORow
    from app.models.review_request_draft import ReviewRequestDraft
    from app.models.review_run import ReviewRun
    from app.models.user import User


class ReviewRequestStatus(str, enum.Enum):
    MENUNGGU_REVIEW = "menunggu_review"
    DALAM_PROSES = "dalam_proses"
    SIAP_DIVERIFIKASI = "siap_diverifikasi"
    SELESAI_REVISI = "selesai_revisi"
    SELESAI_DISETUJUI = "selesai_disetujui"
    GAGAL = "gagal"


class ProposalCategory(str, enum.Enum):
    K1 = "K1"
    K2 = "K2"
    K3 = "K3"
    K4 = "K4"


class ReviewRequest(Base):
    """
    Pengajuan TOR/RAB dari Satker.

    Setiap resubmisi membuat record baru dengan parent_request_id ke versi sebelumnya.
    Snapshot hierarki dan unit disimpan immutable saat submit (PRD FR-REQ-02).
    """

    __tablename__ = "review_requests"

    id: Mapped[_uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid.uuid4)

    # Pemilik
    satker_id: Mapped[_uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)

    # Referensi ke baris Master RO — diturunkan dari dataset aktif saat submit
    master_ro_row_id: Mapped[_uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("master_ro_rows.id", ondelete="RESTRICT"), nullable=False)

    # Informasi program (PRD K-12)
    fiscal_year: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)

    # Klaim kategori Satker — diverifikasi Screening 2 (PRD K-04)
    proposal_category: Mapped[str] = mapped_column(
        String(10), ForeignKey("categories.code", name="fk_review_requests_proposal_category"), nullable=False
    )

    # Snapshot hierarki + unit dari baris Master RO saat submit (immutable)
    hierarchy_snapshot: Mapped[dict] = mapped_column(
        JSONB, nullable=False,
        comment="Snapshot: program, activity, kro, ro, unit_eselon1, unit_eselon2"
    )

    # Nomor tampilan dan nama setiap kategori saat diajukan ({kode: {display_code, name}}), agar pengajuan lama tetap
    # tampil apa adanya setelah ROCAN mengubah urutan atau nama kategori.
    category_snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default="{}")

    # Berkas PDF
    tor_storage_key: Mapped[str] = mapped_column(String(1000), nullable=False, comment="Storage key file TOR (tidak dikembalikan ke client)")
    tor_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    rab_storage_key: Mapped[str] = mapped_column(String(1000), nullable=False, comment="Storage key file RAB (tidak dikembalikan ke client)")
    rab_sha256: Mapped[str] = mapped_column(String(64), nullable=False)

    # Metadata berkas (untuk response tanpa membocorkan storage key)
    tor_filename: Mapped[str] = mapped_column(String(500), nullable=False)
    tor_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    rab_filename: Mapped[str] = mapped_column(String(500), nullable=False)
    rab_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)

    # Status dan versi
    status: Mapped[ReviewRequestStatus] = mapped_column(
        Enum(ReviewRequestStatus, name="review_request_status_enum", create_constraint=True, values_callable=enum_values),
        nullable=False, default=ReviewRequestStatus.MENUNGGU_REVIEW, server_default="menunggu_review", index=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")

    # Diverifikasi ROCAN tanpa AI karena review AI gagal (kontrak §3.6); tidak bisa kembali ke AI.
    verified_without_ai: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=sa_false())

    # Jalur ekstraksi — diisi saat pipeline selesai
    extraction_path: Mapped[str | None] = mapped_column(String(20), nullable=True, comment="team1 | docling_fallback | null")

    # Rantai resubmisi
    parent_request_id: Mapped[_uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("review_requests.id", ondelete="SET NULL"), nullable=True, index=True)
    resubmission_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")

    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())

    # Relationships
    satker: Mapped["User"] = relationship("User", back_populates="review_requests", foreign_keys=[satker_id])
    master_ro_row: Mapped["MasterRORow"] = relationship("MasterRORow", back_populates="review_requests", foreign_keys=[master_ro_row_id])
    review_runs: Mapped[list["ReviewRun"]] = relationship("ReviewRun", back_populates="review_request", foreign_keys="ReviewRun.review_request_id")
    hasil_review: Mapped["HasilReview | None"] = relationship("HasilReview", back_populates="review_request", uselist=False)
    parent_request: Mapped["ReviewRequest | None"] = relationship("ReviewRequest", back_populates="resubmissions", foreign_keys=[parent_request_id], remote_side="ReviewRequest.id")
    resubmissions: Mapped[list["ReviewRequest"]] = relationship("ReviewRequest", back_populates="parent_request", foreign_keys=[parent_request_id])
    # Draf revisi yang belum dikirim dari versi ini (paling banyak satu).
    revision_draft: Mapped["ReviewRequestDraft | None"] = relationship(
        "ReviewRequestDraft", back_populates="parent_request", uselist=False, foreign_keys="ReviewRequestDraft.parent_request_id"
    )

    def __repr__(self) -> str:
        return f"<ReviewRequest id={self.id} status={self.status.value!r} v={self.version_number}>"
