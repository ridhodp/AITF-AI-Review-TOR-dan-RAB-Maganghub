"""ORM model untuk entitas USER."""

from typing import TYPE_CHECKING
import enum
from datetime import datetime

import uuid as _uuid

from sqlalchemy import Boolean, CheckConstraint, DateTime, Enum, Index, String, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, enum_values

if TYPE_CHECKING:  # hanya untuk pemeriksa tipe; SQLAlchemy menyelesaikan nama relasi saat runtime
    from app.models.checklist_version import ChecklistVersion
    from app.models.hasil_review import HasilReview
    from app.models.reference_document import ReferenceDocument
    from app.models.review_request import ReviewRequest
    from app.models.review_run import ReviewRun


class UserRole(str, enum.Enum):
    SUPER_ADMIN = "super_admin"
    ROCAN = "rocan"
    SATKER = "satker"


USERNAME_PATTERN = "^[A-Za-z0-9]{3,30}$"


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        Index("uq_users_username_lower", func.lower(text("username")), unique=True),
        CheckConstraint(f"username ~ '{USERNAME_PATTERN}'", name="ck_users_username_format"),
    )

    id: Mapped[_uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid.uuid4)
    # Huruf dan angka saja, 3–30 karakter; unik tanpa membedakan huruf besar/kecil
    # (index pada lower(username)). Disimpan sesuai ketikan untuk ditampilkan.
    username: Mapped[str] = mapped_column(String(30), nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(Enum(UserRole, name="user_role_enum", create_constraint=True, values_callable=enum_values), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")

    # Unit Eselon — wajib diisi untuk role satker (PRD K-05, K-06)
    unit_eselon1_code: Mapped[str | None] = mapped_column(String(50), nullable=True, comment="Kode Unit Eselon I; wajib untuk satker")
    unit_eselon1_name: Mapped[str | None] = mapped_column(String(255), nullable=True, comment="Nama Unit Eselon I")
    unit_eselon2_code: Mapped[str | None] = mapped_column(String(50), nullable=True, comment="Kode Unit Eselon II; wajib untuk satker")
    unit_eselon2_name: Mapped[str | None] = mapped_column(String(255), nullable=True, comment="Nama Unit Eselon II")

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())

    # Relationships
    review_requests: Mapped[list["ReviewRequest"]] = relationship("ReviewRequest", back_populates="satker", foreign_keys="ReviewRequest.satker_id")
    checklist_versions: Mapped[list["ChecklistVersion"]] = relationship("ChecklistVersion", back_populates="creator", foreign_keys="ChecklistVersion.created_by")
    reference_documents: Mapped[list["ReferenceDocument"]] = relationship("ReferenceDocument", back_populates="uploader", foreign_keys="ReferenceDocument.uploaded_by")
    hasil_reviews_finalized: Mapped[list["HasilReview"]] = relationship("HasilReview", back_populates="finalizer", foreign_keys="HasilReview.finalized_by")
    review_runs_started: Mapped[list["ReviewRun"]] = relationship("ReviewRun", back_populates="starter", foreign_keys="ReviewRun.started_by")

    def __repr__(self) -> str:
        return f"<User id={self.id} username={self.username!r} role={self.role.value!r}>"
