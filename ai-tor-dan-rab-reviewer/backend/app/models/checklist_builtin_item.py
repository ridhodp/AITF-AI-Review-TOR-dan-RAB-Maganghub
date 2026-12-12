"""ORM model item checklist bawaan Tim 1 (pemeriksaan statis berbasis aturan dan tabel acuan)."""

from datetime import datetime

import uuid as _uuid

from sqlalchemy import Boolean, CheckConstraint, DateTime, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base

BUILTIN_INSPECTION_TYPES = ("format_completeness", "reference_table")
BUILTIN_METHODS = ("rule", "lookup", "llm")


class ChecklistBuiltinItem(Base):
    """
    Satu pemeriksaan statis milik Tim 1: Lapis A (format/kelengkapan, ``rule``), tabel acuan
    BAS/SBM (``lookup``), atau butir TOR yang dinilai LLM Tim A dengan teks terkunci (``llm``, I.M-I.R). Aturannya tertanam di modul Tim 1, jadi ROCAN
    tidak bisa menambah atau mengubahnya; di setiap versi checklist ROCAN hanya
    mengaktifkan atau menonaktifkannya.

    Diisi lewat ``scripts/import_checklist_builtin_items.py``. Versi checklist baru
    menyalin item yang ``is_active``; ``id`` dipakai sebagai ``item_id`` di versi,
    sehingga stabil antarversi. Item yang ditarik Tim 1 cukup dinonaktifkan agar
    versi lama yang menyalinnya tetap utuh.
    """

    __tablename__ = "checklist_builtin_items"
    __table_args__ = (
        UniqueConstraint("display_code", name="uq_checklist_builtin_items_display_code"),
        CheckConstraint(
            "inspection_type IN ('format_completeness', 'reference_table')",
            name="ck_checklist_builtin_items_inspection_type",
        ),
        CheckConstraint("method IN ('rule', 'lookup', 'llm')", name="ck_checklist_builtin_items_method"),
        CheckConstraint("applies_to IN ('tor', 'rab', 'tor_rab')", name="ck_checklist_builtin_items_applies_to"),
    )

    id: Mapped[_uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid.uuid4)
    # Kode item checklist klien, mis. "I.F.1"; hasil Lapis A dicocokkan lewat kode ini (kontrak §4.4).
    display_code: Mapped[str] = mapped_column(String(100), nullable=False)
    section: Mapped[str] = mapped_column(String(255), nullable=False)
    inspection_type: Mapped[str] = mapped_column(String(30), nullable=False)
    method: Mapped[str] = mapped_column(String(20), nullable=False)
    # Dokumen yang diperiksa: tor, rab, atau tor_rab.
    applies_to: Mapped[str] = mapped_column(String(10), nullable=False, default="tor_rab", server_default="tor_rab")
    criterion: Mapped[str] = mapped_column(Text, nullable=False)
    instructions: Mapped[str | None] = mapped_column(Text, nullable=True)
    pass_criteria: Mapped[str | None] = mapped_column(Text, nullable=True)
    source: Mapped[str | None] = mapped_column(Text, nullable=True)
    evidence_requirements: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default="{}")
    # Urutan tampil di checklist (urutan dalam berkas Tim 1).
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())

    def __repr__(self) -> str:
        return f"<ChecklistBuiltinItem {self.display_code} {self.method} active={self.is_active}>"
