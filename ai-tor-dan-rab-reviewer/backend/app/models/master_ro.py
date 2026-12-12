"""ORM model Master RO: satu baris hierarki anggaran per tahun, diisi manual oleh ROCAN."""

from typing import TYPE_CHECKING
from datetime import datetime

import uuid as _uuid

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:  # hanya untuk pemeriksa tipe; SQLAlchemy menyelesaikan nama relasi saat runtime
    from app.models.review_request import ReviewRequest


class MasterRORow(Base):
    """
    Satu RO beserta hierarki (Program → Kegiatan → KRO → RO) dan satu satuan kerja.

    RO yang dikerjakan beberapa satuan kerja disimpan sebagai satu baris per satuan kerja.
    Baris baru tersembunyi (``is_active = False``) sampai diaktifkan ROCAN; hanya
    baris aktif yang tampil di dropdown pengajuan. Kode disimpan sebagai string
    agar nol di depan tidak hilang (PRD FR-MRO-02).
    """

    __tablename__ = "master_ro_rows"
    __table_args__ = (
        UniqueConstraint(
            "fiscal_year", "program_code", "activity_code", "kro_code", "ro_code",
            "unit_eselon1_code", "unit_eselon2_code",
            name="uq_master_ro_rows_combination",
        ),
        Index("ix_master_ro_rows_fiscal_year_is_active", "fiscal_year", "is_active"),
    )

    id: Mapped[_uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid.uuid4)
    fiscal_year: Mapped[int] = mapped_column(Integer, nullable=False)

    program_code: Mapped[str] = mapped_column(String(50), nullable=False)
    program_name: Mapped[str] = mapped_column(String(500), nullable=False)
    activity_code: Mapped[str] = mapped_column(String(50), nullable=False)
    activity_name: Mapped[str] = mapped_column(String(500), nullable=False)
    kro_code: Mapped[str] = mapped_column(String(50), nullable=False)
    kro_name: Mapped[str] = mapped_column(String(500), nullable=False)
    ro_code: Mapped[str] = mapped_column(String(50), nullable=False)
    ro_name: Mapped[str] = mapped_column(String(500), nullable=False)
    unit_eselon1_code: Mapped[str] = mapped_column(String(50), nullable=False)
    unit_eselon1_name: Mapped[str] = mapped_column(String(255), nullable=False)
    unit_eselon2_code: Mapped[str] = mapped_column(String(50), nullable=False)
    unit_eselon2_name: Mapped[str] = mapped_column(String(255), nullable=False)

    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    created_by: Mapped[_uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL", name="fk_master_ro_rows_created_by"), nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())

    review_requests: Mapped[list["ReviewRequest"]] = relationship("ReviewRequest", back_populates="master_ro_row", foreign_keys="ReviewRequest.master_ro_row_id")

    def __repr__(self) -> str:
        return f"<MasterRORow {self.fiscal_year} {self.program_code}/{self.activity_code}/{self.kro_code}/{self.ro_code}>"
