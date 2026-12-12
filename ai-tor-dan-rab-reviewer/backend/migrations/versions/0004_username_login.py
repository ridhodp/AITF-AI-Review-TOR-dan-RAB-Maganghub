"""Login memakai username alfanumerik, menggantikan NIP.

Keputusan 14 Nov 2026: pengguna masuk dengan username berisi huruf dan angka
saja (3–30 karakter), unik tanpa membedakan huruf besar/kecil. NIP tidak dipakai
lagi; nilai NIP yang sudah ada langsung menjadi username.

- Kolom ``users.nip`` diganti nama menjadi ``username``.
- Index unik ``ix_users_nip`` diganti index unik pada ``lower(username)``.
- ``CHECK`` format sebagai pengaman bila data masuk tanpa lewat API.

Revision ID: 0004_username_login
Revises: 0003_master_ro_single_table
Create Date: 2026-11-14
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0004_username_login"
down_revision: Union[str, Sequence[str], None] = "0003_master_ro_single_table"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

USERNAME_PATTERN = "^[A-Za-z0-9]{3,30}$"


def upgrade() -> None:
    op.drop_index("ix_users_nip", table_name="users")
    op.alter_column("users", "nip", new_column_name="username", comment=None)
    op.create_index("uq_users_username_lower", "users", [sa.text("lower(username)")], unique=True)
    op.create_check_constraint("ck_users_username_format", "users", f"username ~ '{USERNAME_PATTERN}'")


def downgrade() -> None:
    op.drop_constraint("ck_users_username_format", "users", type_="check")
    op.drop_index("uq_users_username_lower", table_name="users")
    op.alter_column("users", "username", new_column_name="nip")
    op.create_index("ix_users_nip", "users", ["nip"], unique=True)
