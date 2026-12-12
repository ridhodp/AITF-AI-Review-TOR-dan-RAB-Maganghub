"""Tabel acuan SBM/BAS diunggah ROCAN sebagai PDF dan diekstrak di worker.

- ``reference_tables``: berkas PDF sumber dan JSON hasil ekstraksi (keduanya di storage), dasar hukum, peringatan
  ekstraksi untuk ROCAN, dan pesan galat. ``fiscal_year`` boleh kosong: BAS berlaku untuk semua tahun anggaran.
- Status ``pending``/``processing``/``failed`` untuk pemrosesan di worker. ``superseded`` dibuang: versi yang diganti
  dihapus, karena SBM/BAS dipakai per tahun dan hasil reviu lama sudah menyimpan rincian pemeriksaannya sendiri.
- Per jenis dan tahun (BAS: satu untuk semua tahun) paling banyak satu tabel aktif dan satu calon penggantinya
  (sedang diproses, draf, atau gagal).
- Baris lama dihapus: skema sebelumnya tidak menyimpan JSON hasil ekstraksi, jadi tidak bisa dibaca pemeriksaan
  (belum ada fitur yang mengisinya).
- ``reference_table_rows.row_number``: urutan baris seperti di dokumen, untuk tampilan isi tabel.

Revision ID: 0020_reference_table_extraction
Revises: 0019_category_traits
Create Date: 2026-12-03
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0020_reference_table_extraction"
down_revision: Union[str, Sequence[str], None] = "0019_category_traits"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_NEW_STATUSES = ("pending", "processing", "draft", "active", "failed")
_OLD_STATUSES = ("draft", "active", "superseded")
_ACTIVE_INDEX = "uq_reference_tables_active"
_CANDIDATE_INDEX = "uq_reference_tables_candidate"
_KEY = ["table_type", sa.text("coalesce(fiscal_year, 0)")]


def _replace_status_enum(values: tuple[str, ...], mapping: str, default: str) -> None:
    op.execute("ALTER TABLE reference_tables ALTER COLUMN status DROP DEFAULT")
    op.execute("ALTER TYPE reference_table_status_enum RENAME TO reference_table_status_enum_old")
    sa.Enum(*values, name="reference_table_status_enum").create(op.get_bind())
    op.execute(f"ALTER TABLE reference_tables ALTER COLUMN status TYPE reference_table_status_enum USING ({mapping})::reference_table_status_enum")
    op.execute(f"ALTER TABLE reference_tables ALTER COLUMN status SET DEFAULT '{default}'")
    op.execute("DROP TYPE reference_table_status_enum_old")


def upgrade() -> None:
    op.execute("DELETE FROM reference_tables")
    _replace_status_enum(_NEW_STATUSES, "status::text", "pending")
    op.alter_column("reference_tables", "fiscal_year", existing_type=sa.Integer(), nullable=True)
    op.add_column("reference_tables", sa.Column("legal_basis", sa.String(255), nullable=False, server_default=""))
    op.add_column("reference_tables", sa.Column("filename", sa.String(500), nullable=True))
    op.add_column("reference_tables", sa.Column("sha256", sa.String(64), nullable=True))
    op.add_column("reference_tables", sa.Column("pdf_storage_key", sa.String(1000), nullable=True))
    op.add_column("reference_tables", sa.Column("json_storage_key", sa.String(1000), nullable=True))
    op.add_column("reference_tables", sa.Column("warnings", JSONB(), nullable=False, server_default="[]"))
    op.add_column("reference_tables", sa.Column("error_message", sa.Text(), nullable=True))
    op.add_column("reference_tables", sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index(_ACTIVE_INDEX, "reference_tables", _KEY, unique=True, postgresql_where=sa.text("status = 'active'"))
    op.create_index(_CANDIDATE_INDEX, "reference_tables", _KEY, unique=True, postgresql_where=sa.text("status <> 'active'"))
    op.add_column("reference_table_rows", sa.Column("row_number", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    op.drop_column("reference_table_rows", "row_number")
    op.drop_index(_CANDIDATE_INDEX, table_name="reference_tables")
    op.drop_index(_ACTIVE_INDEX, table_name="reference_tables")
    for column in ("processed_at", "error_message", "warnings", "json_storage_key", "pdf_storage_key", "sha256", "filename",
                   "legal_basis"):
        op.drop_column("reference_tables", column)
    # Versi tanpa tahun (BAS) dan yang belum selesai diproses tidak punya padanan di skema lama.
    op.execute("DELETE FROM reference_tables WHERE fiscal_year IS NULL OR status IN ('pending', 'processing', 'failed')")
    op.alter_column("reference_tables", "fiscal_year", existing_type=sa.Integer(), nullable=False)
    _replace_status_enum(_OLD_STATUSES, "status::text", "draft")
