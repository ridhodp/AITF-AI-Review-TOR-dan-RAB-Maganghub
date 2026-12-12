"""Kategori K1-K4: ciri dan contoh diisi teks ``s2_kategori`` llm_config.json (EXP05), sama dengan data latih allscreen.

Isi kategori sebelumnya ditulis ROCAN dalam bentuk pertanyaan ("Apakah RO merupakan ...?") dan contoh berupa kalimat,
sedangkan adapter allscreen dilatih dengan baris definisi Tim B ("K1 RO Wajib: <ciri>. Contoh: <contoh>"). Maknanya
sama; Tim B menulis ulang kriteria ROCAN dan mengisi K4 (kategori sisa) yang sebelumnya kosong. Sesudah migrasi ini
baris KATEGORI di prompt S2 sama persis dengan ``s2_kategori`` (dijaga
``test_the_category_lines_built_from_the_table_are_the_training_lines_of_llm_config``). ROCAN tetap bisa mengubah atau
menambah kategori di halaman Kategori.

Hanya kategori yang kode dan namanya masih sama dengan llm_config yang diganti; kategori yang sudah diganti nama tidak
disentuh. Teks disalin ke sini (bukan dibaca dari llm_config.json) agar migrasi tidak berubah bila file itu diganti.

Downgrade tidak mengembalikan teks lama (bisa berbeda di setiap lingkungan): backup tabel ``categories`` dengan
``pg_dump`` sebelum upgrade bila teks lama perlu bisa dipulihkan.

Revision ID: 0021_category_llm_config_texts
Revises: 0020_reference_table_extraction
Create Date: 2026-12-06
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0021_category_llm_config_texts"
down_revision: Union[str, Sequence[str], None] = "0020_reference_table_extraction"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# kode -> (nama, ciri, contoh), dari s2_kategori llm_config.json EXP05.
TEXTS = {
    "K1": ("RO Wajib",
           "RO wajib dan mengikat yang ditetapkan melalui kebijakan penganggaran nasional dan harus terus berjalan: "
           "Prioritas Presiden, belanja operasional dasar (gaji dan tunjangan, operasional perkantoran), layanan inti PNBP "
           "(layanan perizinan, layanan sertifikasi), layanan publik esensial, atau Operational Maintenance (OM) sarana yang "
           "sudah beroperasi",
           "Pusat Data Nasional (PDN), PP TUNAS, gaji dan tunjangan, operasional perkantoran, layanan perizinan, layanan sertifikasi"),
    "K2": ("RO Prioritas Strategis",
           "Prioritas Menteri, pengembangan layanan publik esensial, pendukung PNBP, kontrak tahun jamak (multiyears), atau "
           "amanat Inpres/Perpres untuk RO ini",
           "kajian tarif PNBP, pengembangan dashboard dan sistem, kontrak tahun jamak"),
    "K3": ("RO Strategis/Diskresioner",
           "Mendukung Prioritas Presiden secara tidak langsung, terkait sasaran atau indikator Renstra tetapi tidak memenuhi "
           "K1 atau K2, atau layanan dukungan manajemen (keuangan, kepegawaian, umum, perencanaan; termasuk RO di bawah "
           "Program Dukungan Manajemen)",
           "Jaringan Infrastruktur Pemerintah (JIP), Sistem Penghubung Layanan Pemerintah (SPLP)"),
    "K4": ("RO Non-Strategis",
           "Tidak terkait Prioritas Nasional, tugas dan fungsi Satker, maupun kinerja strategis kementerian; otomatis bila "
           "K1-K3 tidak terbukti",
           "kegiatan seremonial tidak substansial, studi banding tanpa output terukur"),
}


def upgrade() -> None:
    categories = sa.table("categories", sa.column("code", sa.String), sa.column("name", sa.String),
                          sa.column("traits", JSONB), sa.column("example", sa.Text))
    for code, (name, trait, example) in TEXTS.items():
        op.execute(categories.update()
                   .where(categories.c.code == code, categories.c.name == name)
                   .values(traits=[trait], example=example))


def downgrade() -> None:
    pass  # teks lama tidak disimpan; lihat docstring
