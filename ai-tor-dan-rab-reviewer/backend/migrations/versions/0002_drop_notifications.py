"""Hapus tabel notifications: fitur notifikasi di luar scope.

Notifikasi in-app dan email tidak dibutuhkan klien (keputusan 5 Nov 2026).
Model, endpoint, service, dan task Celery-nya sudah dihapus. Downgrade
membuat ulang tabel dengan bentuk yang sama seperti di 0001 (tanpa data).

Revision ID: 0002_drop_notifications
Revises: 0001_initial_schema_v2
Create Date: 2026-11-09
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002_drop_notifications"
down_revision: Union[str, Sequence[str], None] = "0001_initial_schema_v2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_index("ix_notifications_related_review_id", table_name="notifications")
    op.drop_index("ix_notifications_user_id", table_name="notifications")
    op.drop_table("notifications")


def downgrade() -> None:
    op.create_table(
        "notifications",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("jenis", sa.String(20), nullable=False),
        sa.Column("judul", sa.String(500), nullable=False),
        sa.Column("pesan", sa.Text(), nullable=False),
        sa.Column("related_review_id", sa.UUID(), nullable=True),
        sa.Column("is_read", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["related_review_id"], ["review_requests.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_notifications_user_id", "notifications", ["user_id"])
    op.create_index("ix_notifications_related_review_id", "notifications", ["related_review_id"])
