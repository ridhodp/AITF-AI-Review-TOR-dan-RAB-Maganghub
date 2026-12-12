"""ORM models untuk tabel acuan BAS/SBM — pemeriksaan deterministik IV.B/IV.C (PRD K-07, K-08).

ROCAN mengunggah PDF peraturan; worker mengekstraknya dengan ekstraktor Tim A menjadi JSON (di storage) yang dibaca
``checklist_rab``. Versi aktif menggantikan JSON bawaan (``third_party/tima/checklist/rules``) untuk jenis dan tahunnya.
"""

from typing import TYPE_CHECKING
import enum
from datetime import datetime

import uuid as _uuid

from sqlalchemy import DateTime, Enum, ForeignKey, Index, Integer, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, enum_values

if TYPE_CHECKING:  # hanya untuk pemeriksa tipe; SQLAlchemy menyelesaikan nama relasi saat runtime
    from app.models.reference_document import ReferenceDocument


class ReferenceTableType(str, enum.Enum):
    BAS = "bas"
    SBM = "sbm"


class ReferenceTableStatus(str, enum.Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    DRAFT = "draft"
    ACTIVE = "active"
    FAILED = "failed"


class ReferenceTable(Base):
    """
    Tabel acuan BAS atau SBM per tahun anggaran (BAS: ``fiscal_year`` kosong, berlaku untuk semua tahun).
    Hasil ekstraksi berstatus draft dan harus diperiksa ROCAN sebelum diaktifkan (PRD K-08).
    Per (table_type, fiscal_year) paling banyak satu versi active dan satu calon penggantinya (status lain); versi yang
    diganti dihapus.
    """

    __tablename__ = "reference_tables"
    __table_args__ = (
        Index("uq_reference_tables_active", "table_type", text("coalesce(fiscal_year, 0)"), unique=True,
              postgresql_where=text("status = 'active'")),
        Index("uq_reference_tables_candidate", "table_type", text("coalesce(fiscal_year, 0)"), unique=True,
              postgresql_where=text("status <> 'active'")),
    )

    id: Mapped[_uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid.uuid4)
    table_type: Mapped[ReferenceTableType] = mapped_column(
        Enum(ReferenceTableType, name="reference_table_type_enum", create_constraint=True, values_callable=enum_values), nullable=False
    )
    fiscal_year: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    legal_basis: Mapped[str] = mapped_column(String(255), nullable=False, default="", server_default="", comment="Dasar hukum, mis. KMK 296/2026")
    source_document_id: Mapped[_uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("reference_documents.id", ondelete="SET NULL"), nullable=True)
    status: Mapped[ReferenceTableStatus] = mapped_column(
        Enum(ReferenceTableStatus, name="reference_table_status_enum", create_constraint=True, values_callable=enum_values),
        nullable=False, default=ReferenceTableStatus.PENDING, server_default="pending", index=True
    )
    filename: Mapped[str | None] = mapped_column(String(500), nullable=True)
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    pdf_storage_key: Mapped[str | None] = mapped_column(String(1000), nullable=True, comment="PDF sumber; tidak dikembalikan ke client")
    json_storage_key: Mapped[str | None] = mapped_column(String(1000), nullable=True, comment="JSON hasil ekstraksi yang dibaca checklist_rab")
    warnings: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default="[]",
                                           comment="Peringatan ekstraksi untuk ROCAN: [{kode, judul, penjelasan, lokasi[], halaman[]}]")
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    verification_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[_uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    source_document: Mapped["ReferenceDocument | None"] = relationship("ReferenceDocument", back_populates="reference_tables")
    rows: Mapped[list["ReferenceTableRow"]] = relationship("ReferenceTableRow", back_populates="table", cascade="all, delete-orphan",
                                                         passive_deletes=True)

    def __repr__(self) -> str:
        return f"<ReferenceTable type={self.table_type.value!r} year={self.fiscal_year} status={self.status.value!r}>"


class ReferenceTableRow(Base):
    """Satu baris BAS atau SBM untuk tampilan isi tabel; yang dibaca pemeriksaan adalah JSON di storage."""

    __tablename__ = "reference_table_rows"

    id: Mapped[_uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid.uuid4)
    table_id: Mapped[_uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("reference_tables.id", ondelete="CASCADE"), nullable=False, index=True)
    values: Mapped[dict] = mapped_column(JSONB, nullable=False, comment="Nilai kolom sesuai table_type: bas={kode_akun,uraian,...} sbm={kode,uraian,satuan,besaran,...}")
    row_number: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    source_page: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="Halaman fisik dokumen sumber untuk audit")

    # Relationships
    table: Mapped["ReferenceTable"] = relationship("ReferenceTable", back_populates="rows")

    def __repr__(self) -> str:
        return f"<ReferenceTableRow table_id={self.table_id} page={self.source_page}>"
