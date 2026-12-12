"""Urutan kategori yang bisa diatur ROCAN, dan nomor+nama kategori yang dibekukan di setiap pengajuan.

``categories.position`` diisi dari urutan sebelumnya (nomor kode, kategori cadangan terakhir), jadi tampilan tidak
berubah. ``review_requests.category_snapshot`` untuk pengajuan yang sudah ada diisi dengan nomor dan nama sekarang:
itulah yang mereka tampilkan selama ini.

Revision ID: 0018_category_order
Revises: 0017_review_request_drafts
Create Date: 2026-11-27
"""
import json
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0018_category_order"
down_revision: Union[str, Sequence[str], None] = "0017_review_request_drafts"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("categories", sa.Column("position", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("review_requests", sa.Column("category_snapshot", JSONB(), nullable=False, server_default="{}"))
    conn = op.get_bind()
    rows = conn.execute(sa.text("SELECT code, name, is_fallback FROM categories")).all()
    ordered = sorted(rows, key=lambda row: (row.is_fallback, int(row.code[1:])))
    snapshot = {}
    for number, row in enumerate(ordered, start=1):
        conn.execute(sa.text("UPDATE categories SET position = :position WHERE code = :code"), {"position": number, "code": row.code})
        snapshot[row.code] = {"display_code": f"K{number}", "name": row.name}
    conn.execute(sa.text("UPDATE review_requests SET category_snapshot = CAST(:snapshot AS jsonb)"), {"snapshot": json.dumps(snapshot)})


def downgrade() -> None:
    op.drop_column("review_requests", "category_snapshot")
    op.drop_column("categories", "position")
