"""Master RO menjadi satu tabel untuk input manual oleh ROCAN.

Keputusan 14 Nov 2026: Master RO diisi lewat form (bukan impor file RENJA).
Konsep "dataset" per file dan laporan issue impor tidak dipakai lagi:

- ``master_ro_rows`` mendapat ``fiscal_year``, ``is_active`` (baris baru
  tersembunyi sampai diaktifkan ROCAN), ``created_by``, ``created_at``,
  ``updated_at``; kolom khusus impor (``dataset_id``, ``row_number``, ``raw``,
  ``has_issue``) dihapus.
- Tabel ``master_ro_datasets`` dan ``master_ro_issues`` beserta enum-nya dihapus.
- Kombinasi tahun + hierarki + pasangan unit dibuat unik.

Revision ID: 0003_master_ro_single_table
Revises: 0002_drop_notifications
Create Date: 2026-11-14
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0003_master_ro_single_table"
down_revision: Union[str, Sequence[str], None] = "0002_drop_notifications"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

COMBINATION = [
    "fiscal_year", "program_code", "activity_code", "kro_code", "ro_code",
    "unit_eselon1_code", "unit_eselon2_code",
]


def upgrade() -> None:
    op.add_column("master_ro_rows", sa.Column("fiscal_year", sa.Integer(), nullable=True))
    op.add_column("master_ro_rows", sa.Column("is_active", sa.Boolean(), server_default="false", nullable=False))
    op.add_column("master_ro_rows", sa.Column("created_by", sa.UUID(), nullable=True))
    op.add_column("master_ro_rows", sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False))
    op.add_column("master_ro_rows", sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False))

    # Pindahkan data dari dataset: tahun, status aktif, dan pengimpor.
    op.execute("""
        UPDATE master_ro_rows AS r
        SET fiscal_year = d.fiscal_year,
            is_active = (d.status = 'active' AND NOT r.has_issue),
            created_by = d.imported_by
        FROM master_ro_datasets AS d
        WHERE r.dataset_id = d.id
    """)
    # Salinan usang yang tidak dipakai pengajuan dibuang agar tidak bertabrakan dengan
    # aturan unik: baris dataset superseded, dan baris draf untuk tahun yang sudah
    # punya dataset aktif. Draf untuk tahun tanpa dataset aktif dipertahankan sebagai
    # baris tersembunyi (is_active = false).
    op.execute("""
        DELETE FROM master_ro_rows AS r
        USING master_ro_datasets AS d
        WHERE r.dataset_id = d.id
          AND NOT EXISTS (SELECT 1 FROM review_requests rr WHERE rr.master_ro_row_id = r.id)
          AND (
                d.status = 'superseded'
             OR (d.status = 'draft' AND EXISTS (
                    SELECT 1 FROM master_ro_datasets a
                    WHERE a.fiscal_year = d.fiscal_year AND a.status = 'active'))
          )
    """)
    op.alter_column("master_ro_rows", "fiscal_year", nullable=False)
    op.create_foreign_key(
        "fk_master_ro_rows_created_by", "master_ro_rows", "users", ["created_by"], ["id"], ondelete="SET NULL",
    )

    # Kolom khusus impor; index dan FK pada kolom ikut terhapus bersamanya.
    for column in ("dataset_id", "row_number", "raw", "has_issue"):
        op.drop_column("master_ro_rows", column)

    op.drop_table("master_ro_issues")
    op.drop_table("master_ro_datasets")
    sa.Enum(name="master_ro_issue_type_enum").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="dataset_status_enum").drop(op.get_bind(), checkfirst=True)

    op.create_unique_constraint("uq_master_ro_rows_combination", "master_ro_rows", COMBINATION)
    op.create_index("ix_master_ro_rows_fiscal_year_is_active", "master_ro_rows", ["fiscal_year", "is_active"])


def downgrade() -> None:
    op.drop_index("ix_master_ro_rows_fiscal_year_is_active", table_name="master_ro_rows")
    op.drop_constraint("uq_master_ro_rows_combination", "master_ro_rows", type_="unique")

    op.create_table(
        "master_ro_datasets",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("fiscal_year", sa.Integer(), nullable=False),
        sa.Column("source_filename", sa.String(500), nullable=False),
        sa.Column("source_sha256", sa.String(64), nullable=False),
        sa.Column("status", sa.Enum("draft", "active", "superseded", name="dataset_status_enum", create_constraint=True), server_default="draft", nullable=False),
        sa.Column("row_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("valid_row_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("imported_by", sa.UUID(), nullable=False),
        sa.Column("imported_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["imported_by"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_master_ro_datasets_fiscal_year", "master_ro_datasets", ["fiscal_year"])
    op.create_index("ix_master_ro_datasets_status", "master_ro_datasets", ["status"])
    op.create_table(
        "master_ro_issues",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("dataset_id", sa.UUID(), nullable=False),
        sa.Column("row_number", sa.Integer(), nullable=False),
        sa.Column("issue", sa.Enum("missing_value", "duplicate_combination", "inconsistent_metadata", "unparseable_code", name="master_ro_issue_type_enum", create_constraint=True), nullable=False),
        sa.Column("column", sa.String(100), nullable=True),
        sa.ForeignKeyConstraint(["dataset_id"], ["master_ro_datasets.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_master_ro_issues_dataset_id", "master_ro_issues", ["dataset_id"])

    op.add_column("master_ro_rows", sa.Column("dataset_id", sa.UUID(), nullable=True))
    op.add_column("master_ro_rows", sa.Column("row_number", sa.Integer(), nullable=True))
    op.add_column("master_ro_rows", sa.Column("raw", postgresql.JSONB(), server_default="{}", nullable=False))
    op.add_column("master_ro_rows", sa.Column("has_issue", sa.Boolean(), server_default="false", nullable=False))

    # Satu dataset per tahun; aktif bila ada baris aktif. Pengimpor diambil dari
    # pembuat baris, atau pengguna mana pun bila semua baris tanpa pembuat.
    op.execute("""
        INSERT INTO master_ro_datasets (id, fiscal_year, source_filename, source_sha256, status, row_count, valid_row_count, imported_by)
        SELECT gen_random_uuid(), r.fiscal_year, 'manual', repeat('0', 64),
               CASE WHEN bool_or(r.is_active) THEN 'active' ELSE 'draft' END::dataset_status_enum,
               count(*), count(*),
               COALESCE((array_agg(r.created_by) FILTER (WHERE r.created_by IS NOT NULL))[1],
                        (SELECT id FROM users ORDER BY created_at LIMIT 1))
        FROM master_ro_rows r
        GROUP BY r.fiscal_year
    """)
    op.execute("""
        UPDATE master_ro_rows AS r
        SET dataset_id = d.id,
            row_number = n.rn,
            has_issue = NOT r.is_active
        FROM master_ro_datasets d,
             (SELECT id, row_number() OVER (PARTITION BY fiscal_year ORDER BY created_at, id) AS rn FROM master_ro_rows) n
        WHERE d.fiscal_year = r.fiscal_year AND n.id = r.id
    """)
    op.alter_column("master_ro_rows", "dataset_id", nullable=False)
    op.alter_column("master_ro_rows", "row_number", nullable=False)
    op.create_foreign_key(None, "master_ro_rows", "master_ro_datasets", ["dataset_id"], ["id"], ondelete="CASCADE")
    op.create_index("ix_master_ro_rows_dataset_id", "master_ro_rows", ["dataset_id"])
    op.create_index("ix_master_ro_rows_has_issue", "master_ro_rows", ["has_issue"])

    op.drop_constraint("fk_master_ro_rows_created_by", "master_ro_rows", type_="foreignkey")
    for column in ("updated_at", "created_at", "created_by", "is_active", "fiscal_year"):
        op.drop_column("master_ro_rows", column)
