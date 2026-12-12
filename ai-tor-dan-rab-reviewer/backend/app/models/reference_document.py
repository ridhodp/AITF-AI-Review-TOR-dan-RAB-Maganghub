"""ORM model untuk REFERENCE_DOCUMENT — korpus RAG dokumen acuan (PRD K-02)."""

from typing import TYPE_CHECKING
import enum
from datetime import datetime

import uuid as _uuid

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Integer, String, Text, false, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, enum_values

if TYPE_CHECKING:  # hanya untuk pemeriksa tipe; SQLAlchemy menyelesaikan nama relasi saat runtime
    from app.models.reference_table import ReferenceTable
    from app.models.user import User


class ReferenceDocumentStatus(str, enum.Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    ACTIVE = "active"
    FAILED = "failed"
    INACTIVE = "inactive"


class ReferenceDocumentValidity(str, enum.Enum):
    BERLAKU = "berlaku"
    DRAF = "draf"
    HISTORIS = "historis"


class ReferenceDocument(Base):
    """
    Dokumen acuan yang diingest ke Qdrant untuk retrieval RAG.
    Ingestion idempoten berdasarkan sha256 (PRD FR-DOC-06).
    Chunk dokumen inactive tidak diambil retrieval (PRD FR-DOC-06).
    """

    __tablename__ = "reference_documents"

    id: Mapped[_uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid.uuid4)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    doc_type: Mapped[str] = mapped_column(String(50), nullable=False, comment="rpjmn|renstra|rkp|sbm|bas|kepmen|pmk|perpres|pkpn|pn_sbpi|lainnya")
    number: Mapped[str | None] = mapped_column(String(255), nullable=True, comment="Nomor peraturan/dokumen")
    effective_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    validity: Mapped[ReferenceDocumentValidity] = mapped_column(
        Enum(ReferenceDocumentValidity, name="reference_document_validity_enum", create_constraint=True, values_callable=enum_values),
        nullable=False, default=ReferenceDocumentValidity.BERLAKU
    )

    filename: Mapped[str] = mapped_column(String(500), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, comment="Ingestion idempoten berdasarkan checksum ini")
    storage_key: Mapped[str] = mapped_column(String(1000), nullable=False, comment="Storage key internal — tidak dikembalikan ke client")

    status: Mapped[ReferenceDocumentStatus] = mapped_column(
        Enum(ReferenceDocumentStatus, name="reference_document_status_enum", create_constraint=True, values_callable=enum_values),
        nullable=False, default=ReferenceDocumentStatus.PENDING, server_default="pending", index=True
    )
    chunks_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    needs_reingest: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false(),
        comment="Judul/tahun diubah sejak di-embed; ingest ulang memperbarui vektornya",
    )

    uploaded_by: Mapped[_uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    uploader: Mapped["User"] = relationship("User", back_populates="reference_documents", foreign_keys=[uploaded_by])
    reference_tables: Mapped[list["ReferenceTable"]] = relationship("ReferenceTable", back_populates="source_document")

    def __repr__(self) -> str:
        return f"<ReferenceDocument title={self.title!r} status={self.status.value!r}>"
