"""
ORM model untuk entitas CHECKLIST_VERSION.
Menyimpan versi checklist yang digunakan sebagai kriteria review AI.
"""

from typing import TYPE_CHECKING
from datetime import datetime

import uuid as _uuid

from sqlalchemy import Boolean, DateTime, ForeignKey, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:  # hanya untuk pemeriksa tipe; SQLAlchemy menyelesaikan nama relasi saat runtime
    from app.models.review_run import ReviewRun
    from app.models.user import User


class ChecklistVersion(Base):
    """
    Tabel versi checklist review.

    Setiap kali ROCAN mengunggah checklist baru (.xlsx), sebuah record baru
    dibuat dan dijadikan aktif. Tepat satu versi boleh aktif pada satu waktu
    (Property 9). Versi lama tetap tersimpan untuk keperluan audit.

    Kolom JSONB:
        screening_1_items: list[{item_id, kriteria, tipe, instruksi_llm}]
        screening_2_items: list[{item_id, kriteria, instruksi_llm}]
    """

    __tablename__ = "checklist_versions"

    # Primary key
    id: Mapped[_uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=_uuid.uuid4,
    )

    # Metadata versi
    nama_versi: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment="Nama/label versi checklist, misal: 'Checklist TOR-RAB v1.0'",
    )

    # Item checklist dalam JSONB — struktur per PRD FR-CHK-02
    # Setiap item: {item_id, display_code, section, inspection_type, method, executor,
    #               criterion, instructions, pass_criteria, source, parent_item_id, evidence_requirements}
    screening_1_items: Mapped[dict | list | None] = mapped_column(
        JSONB,
        nullable=True,
        comment="Item Screening 1 (format, substansi, tabel acuan, kesesuaian TOR-RAB). inspection_type != categorization.",
    )
    screening_2_items: Mapped[dict | list | None] = mapped_column(
        JSONB,
        nullable=True,
        comment="Item Screening 2 — tepat satu item categorization (PRD §7.9).",
    )

    # Status aktif (Property 9: hanya satu yang aktif pada satu waktu)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
        index=True,
        comment="Checklist yang sedang aktif digunakan untuk review AI",
    )

    # Audit
    created_by: Mapped[_uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        comment="ID pengguna (ROCAN) yang mengunggah checklist ini",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        comment="Waktu pengunggahan checklist",
    )

    # -------------------------------------------------------------------------
    # Relationships
    # -------------------------------------------------------------------------
    creator: Mapped["User"] = relationship(
        "User",
        back_populates="checklist_versions",
        foreign_keys=[created_by],
    )
    review_runs: Mapped[list["ReviewRun"]] = relationship(
        "ReviewRun",
        back_populates="checklist_version",
        foreign_keys="ReviewRun.checklist_version_id",
    )

    def __repr__(self) -> str:
        return (
            f"<ChecklistVersion id={self.id} nama={self.nama_versi!r} "
            f"is_active={self.is_active}>"
        )
