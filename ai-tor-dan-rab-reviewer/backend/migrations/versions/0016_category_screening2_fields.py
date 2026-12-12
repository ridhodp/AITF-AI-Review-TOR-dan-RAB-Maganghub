"""Kategori: pertanyaan, bagian TOR, dan jenis dokumen acuan untuk pengecekan kategori per kategori.

Pengecekan kategori (Screening 2) kini satu inference per kategori dengan format SFT Tim B. Yang dulu tertulis di
konfigurasi Tim B (``CHECKLISTS_SCREENING2``: ``teks``, ``queries``, ``acuan``) dipindah ke data kategori agar bisa
dilihat dan diubah ROCAN di halaman Kategori. K1-K3 diisi dari konfigurasi itu bila belum diisi.

Revision ID: 0016_category_screening2_fields
Revises: 0015_drop_master_ro_priority
Create Date: 2026-11-27
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0016_category_screening2_fields"
down_revision: Union[str, Sequence[str], None] = "0015_drop_master_ro_priority"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Dari CHECKLISTS_SCREENING2 (Tim B): teks -> pertanyaan, queries -> bagian TOR, acuan -> jenis dokumen acuan.
SEED = {
    "K1": ("Apakah RO merupakan RO wajib dan mengikat seperti Prioritas Presiden, belanja operasional dasar, layanan inti "
           "PNBP, layanan publik esensial, Operational Maintenance (OM)?",
           ["rincian_output", "dasar_hukum", "latar_belakang", "gambaran_umum"], ["pkpn"]),
    "K2": ("Apakah RO merupakan Prioritas Menteri, pengembangan layanan publik esensial, pendukung PNBP, kontrak "
           "multiyears/tahun jamak, amanat Inpres, amanat Perpres?",
           ["rincian_output", "dasar_hukum", "latar_belakang", "gambaran_umum", "kurun_waktu"], ["direktif_presiden", "perpres"]),
    "K3": ("Apakah RO merupakan pendukung Prioritas Presiden secara tidak langsung, atau terkait Renstra namun tidak "
           "memenuhi Kriteria Kategori 1 maupun Kategori 2, atau layanan dukungan manajemen?",
           ["rincian_output", "latar_belakang", "gambaran_umum"], ["renstra"]),
}


def upgrade() -> None:
    op.add_column("categories", sa.Column("question", sa.Text(), nullable=False, server_default=""))
    op.add_column("categories", sa.Column("tor_sections", JSONB(), nullable=False, server_default="[]"))
    op.add_column("categories", sa.Column("reference_types", JSONB(), nullable=False, server_default="[]"))
    categories = sa.table("categories", sa.column("code", sa.String), sa.column("is_fallback", sa.Boolean),
                          sa.column("question", sa.Text), sa.column("tor_sections", JSONB), sa.column("reference_types", JSONB))
    for code, (question, sections, types) in SEED.items():
        op.execute(categories.update()
                   .where(categories.c.code == code, categories.c.is_fallback.is_(False), categories.c.question == "")
                   .values(question=question, tor_sections=sections, reference_types=types))


def downgrade() -> None:
    for column in ("reference_types", "tor_sections", "question"):
        op.drop_column("categories", column)
