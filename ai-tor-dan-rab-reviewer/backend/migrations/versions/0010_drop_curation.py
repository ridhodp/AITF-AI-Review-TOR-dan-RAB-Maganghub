"""Hapus tabel kurasi data SFT (fitur dikeluarkan dari MVP).

Revision ID: 0010_drop_curation
Revises: 0008_unit_kerja
Create Date: 2026-11-23
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0010_drop_curation"
down_revision: Union[str, Sequence[str], None] = "0008_unit_kerja"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_table("curation_exports")
    op.drop_table("curation_samples")
    op.execute("DROP TYPE IF EXISTS export_status_enum")
    op.execute("DROP TYPE IF EXISTS curation_status_enum")


def downgrade() -> None:
    # Bentuk sama dengan migration 0001 (tanpa data).
    op.create_table(
        "curation_samples",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("review_request_id", sa.UUID(), nullable=False),
        sa.Column("hasil_review_id", sa.UUID(), nullable=False),
        sa.Column("item_id", sa.UUID(), nullable=False),
        sa.Column("input_snapshot", postgresql.JSONB(), nullable=False),
        sa.Column("hasil_ai_item", postgresql.JSONB(), nullable=False),
        sa.Column("hasil_final_item", postgresql.JSONB(), nullable=False),
        sa.Column("status", sa.Enum("pending", "approved", "rejected", name="curation_status_enum", create_constraint=True), server_default="pending", nullable=False),
        sa.Column("reviewed_by", sa.UUID(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["review_request_id"], ["review_requests.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["hasil_review_id"], ["hasil_reviews.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["reviewed_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_curation_samples_review_request_id", "curation_samples", ["review_request_id"])
    op.create_index("ix_curation_samples_status", "curation_samples", ["status"])
    op.create_table(
        "curation_exports",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("status", sa.Enum("pending", "processing", "succeeded", "failed", name="export_status_enum", create_constraint=True), server_default="pending", nullable=False),
        sa.Column("storage_key", sa.String(1000), nullable=True),
        sa.Column("sha256", sa.String(64), nullable=True),
        sa.Column("sample_count", sa.Integer(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_by", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )