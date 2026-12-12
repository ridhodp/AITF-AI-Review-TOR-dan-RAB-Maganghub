"""Keep category references stable while allowing more RO categories."""
from alembic import op
import sqlalchemy as sa

revision = "0011_dynamic_categories"
down_revision = "0010_drop_curation"
branch_labels = None
depends_on = None

_COLUMNS = (("review_requests", "proposal_category"), ("hasil_reviews", "final_category"))
_PATTERN = "^K[1-9][0-9]{0,8}$"


def upgrade():
    op.drop_constraint("ck_categories_k4_active", "categories", type_="check")
    op.drop_constraint("ck_categories_code", "categories", type_="check")
    op.alter_column("categories", "code", type_=sa.String(10))
    op.add_column("categories", sa.Column("is_fallback", sa.Boolean(), server_default="false", nullable=False))
    op.execute("UPDATE categories SET is_fallback = true, name = 'RO Non-Strategis' WHERE code = 'K4'")
    op.create_check_constraint("ck_categories_code", "categories", f"code ~ '{_PATTERN}'")
    op.create_check_constraint("ck_categories_fallback_active", "categories", "NOT is_fallback OR is_active")
    op.create_index("uq_categories_fallback", "categories", ["is_fallback"], unique=True,
                    postgresql_where=sa.text("is_fallback"))
    for table, column in _COLUMNS:
        op.alter_column(table, column, type_=sa.String(10), postgresql_using=f"{column}::text")
        op.create_foreign_key(f"fk_{table}_{column}", table, "categories", [column], ["code"])


def downgrade():
    # PostgreSQL rejects the enum conversion when a newer category is already used.
    for table, column in reversed(_COLUMNS):
        op.drop_constraint(f"fk_{table}_{column}", table, type_="foreignkey")
        op.execute(f"ALTER TABLE {table} ALTER COLUMN {column} TYPE {column}_enum USING {column}::{column}_enum")
    op.drop_index("uq_categories_fallback", table_name="categories")
    op.drop_constraint("ck_categories_fallback_active", "categories", type_="check")
    op.drop_constraint("ck_categories_code", "categories", type_="check")
    op.drop_column("categories", "is_fallback")
    op.create_check_constraint("ck_categories_code", "categories", "code IN ('K1', 'K2', 'K3', 'K4')")
    op.create_check_constraint("ck_categories_k4_active", "categories", "code <> 'K4' OR is_active")
    op.alter_column("categories", "code", type_=sa.String(2))
