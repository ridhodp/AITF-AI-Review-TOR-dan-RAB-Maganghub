"""Kategori disederhanakan mengikuti format Screening 2 adapter Tim B: ``<nama>: <ciri>. Contoh: <contoh>``.

- ``traits`` (daftar ciri, teks) menggantikan ``criteria`` (``question``/``detail``/``reference`` per ciri); isian ciri
  lama yang memuat beberapa ciri dipisah " / " dipecah menjadi beberapa ciri.
- ``example`` (Contoh RO, satu per kategori) diisi dari ``detail`` semua ciri lama, digabung berurutan. Kategori
  cadangan tidak diperiksa AI, jadi tidak diberi ciri dan contoh.
- ``question`` (pertanyaan untuk AI) dan ``tor_sections`` (bagian TOR yang dibaca) dihapus: format S2 tidak memakai
  pertanyaan dan membaca seluruh TOR per jendela.

Downgrade tidak bisa mengembalikan isi lama persis (pertanyaan, bagian TOR, dan referensi per ciri hilang): setiap
ciri menjadi satu kriteria, dan contoh RO menjadi keterangan kriteria pertama. Backup tabel ``categories`` dengan
``pg_dump`` sebelum upgrade bila isi lama perlu bisa dipulihkan.

Revision ID: 0019_category_traits
Revises: 0018_category_order
Create Date: 2026-11-29
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0019_category_traits"
down_revision: Union[str, Sequence[str], None] = "0018_category_order"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("categories", sa.Column("traits", JSONB(), nullable=False, server_default="[]"))
    op.add_column("categories", sa.Column("example", sa.Text(), nullable=False, server_default=""))
    # Satu isian ciri lama bisa memuat beberapa ciri dipisah " / " (cara kategorisasi membacanya selama ini).
    op.execute("""
        UPDATE categories c SET
            traits = COALESCE((SELECT jsonb_agg(btrim(part) ORDER BY e.ordinality, p.ordinality)
                               FROM jsonb_array_elements(c.criteria) WITH ORDINALITY e,
                                    regexp_split_to_table(COALESCE(e.value->>'question', ''), ' / ') WITH ORDINALITY p(part, ordinality)
                               WHERE btrim(part) <> ''), '[]'::jsonb),
            example = COALESCE((SELECT string_agg(btrim(e.value->>'detail'), ' ' ORDER BY e.ordinality)
                                FROM jsonb_array_elements(c.criteria) WITH ORDINALITY e
                                WHERE btrim(COALESCE(e.value->>'detail', '')) <> ''), '')
        WHERE NOT c.is_fallback
    """)
    for column in ("criteria", "question", "tor_sections"):
        op.drop_column("categories", column)


def downgrade() -> None:
    op.add_column("categories", sa.Column("criteria", JSONB(), nullable=False, server_default="[]"))
    op.add_column("categories", sa.Column("question", sa.Text(), nullable=False, server_default=""))
    op.add_column("categories", sa.Column("tor_sections", JSONB(), nullable=False, server_default="[]"))
    # Setiap ciri menjadi satu kriteria; contoh RO menjadi keterangan kriteria pertama.
    op.execute("""
        UPDATE categories c SET criteria = COALESCE((
            SELECT jsonb_agg(jsonb_build_object('question', t.value, 'detail', CASE WHEN t.ordinality = 1 AND c.example <> ''
                                                THEN c.example END, 'reference', NULL) ORDER BY t.ordinality)
            FROM jsonb_array_elements_text(c.traits) WITH ORDINALITY t), '[]'::jsonb)
    """)
    op.drop_column("categories", "example")
    op.drop_column("categories", "traits")
