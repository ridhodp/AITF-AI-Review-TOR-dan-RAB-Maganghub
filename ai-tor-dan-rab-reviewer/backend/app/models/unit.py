"""ORM model unit kerja (Eselon I) dan satuan kerja (Eselon II), dikelola ROCAN.

Daftar ini sumber kebenaran unit. Akun Satker dan baris Master RO menyimpan salinan
kode dan nama unit; saat ROCAN mengubah unit, salinan itu ikut diperbarui
(``services/unit_service.py``).
"""
import uuid as _uuid

from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class UnitEselon1(Base):
    __tablename__ = "unit_eselon1"

    id: Mapped[_uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid.uuid4)
    code: Mapped[str] = mapped_column(String(50), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)

    eselon2: Mapped[list["UnitEselon2"]] = relationship(back_populates="eselon1", order_by="UnitEselon2.code")


class UnitEselon2(Base):
    __tablename__ = "unit_eselon2"
    # Kode Eselon II hanya unik di dalam Eselon I-nya (mis. kode 12 dipakai dua unit berbeda).
    __table_args__ = (UniqueConstraint("eselon1_id", "code", name="uq_unit_eselon2_eselon1_code"),)

    id: Mapped[_uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid.uuid4)
    eselon1_id: Mapped[_uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("unit_eselon1.id", ondelete="RESTRICT"), nullable=False)
    code: Mapped[str] = mapped_column(String(50), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)

    eselon1: Mapped[UnitEselon1] = relationship(back_populates="eselon2")
