"""ORM model for the ordered Screening 2 category catalog."""
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Index, Integer, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Category(Base):
    """The stored code stays stable while the fallback moves to the last displayed number."""

    __tablename__ = "categories"
    __table_args__ = (
        CheckConstraint("code ~ '^K[1-9][0-9]{0,8}$'", name="ck_categories_code"),
        CheckConstraint("NOT is_fallback OR is_active", name="ck_categories_fallback_active"),
        Index("uq_categories_fallback", "is_fallback", unique=True, postgresql_where=text("is_fallback")),
    )

    code: Mapped[str] = mapped_column(String(10), primary_key=True)
    is_fallback: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    # Urutan tampil dan urutan pengecekan (nomor K1, K2, ... = posisi); kategori cadangan selalu terakhir.
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")  # untuk Satker, tidak dibaca AI
    # Pengecekan kategori (Screening 2, format adapter Tim B): "<nama>: <ciri>. Contoh: <contoh>".
    traits: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default="[]")  # ciri, teks
    example: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")  # contoh RO
    reference_types: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default="[]")  # jenis dokumen acuan
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())

    def __repr__(self) -> str:
        return f"<Category {self.code} {self.name!r} active={self.is_active}>"
