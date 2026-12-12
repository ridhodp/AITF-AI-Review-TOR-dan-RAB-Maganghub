"""Initial schema v2 — sesuai PRD v2 / contract.md v2.1.

Menggantikan seluruh migrasi sebelumnya (b28c23984a53, c6f3a91d2b70) yang
menggunakan schema lama (master_ro tunggal, task_progresses, schema review lama).

Revision ID: 0001_initial_schema_v2
Revises:
Create Date: 2026-11-03
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial_schema_v2"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # -------------------------------------------------------------------------
    # USERS
    # -------------------------------------------------------------------------
    op.create_table(
        "users",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("nip", sa.String(30), nullable=False),
        sa.Column("nama", sa.String(255), nullable=False),
        sa.Column("hashed_password", sa.String(255), nullable=False),
        sa.Column("role", sa.Enum("super_admin", "rocan", "satker", name="user_role_enum", create_constraint=True), nullable=False),
        sa.Column("email", sa.String(255), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("unit_eselon1_code", sa.String(50), nullable=True, comment="Kode Unit Eselon I; wajib untuk satker"),
        sa.Column("unit_eselon1_name", sa.String(255), nullable=True),
        sa.Column("unit_eselon2_code", sa.String(50), nullable=True, comment="Kode Unit Eselon II; wajib untuk satker"),
        sa.Column("unit_eselon2_name", sa.String(255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_users_nip", "users", ["nip"], unique=True)

    # -------------------------------------------------------------------------
    # MASTER RO DATASETS + ROWS + ISSUES
    # -------------------------------------------------------------------------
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
        "master_ro_rows",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("dataset_id", sa.UUID(), nullable=False),
        sa.Column("row_number", sa.Integer(), nullable=False),
        sa.Column("program_code", sa.String(50), nullable=False),
        sa.Column("program_name", sa.String(500), nullable=False),
        sa.Column("activity_code", sa.String(50), nullable=False),
        sa.Column("activity_name", sa.String(500), nullable=False),
        sa.Column("kro_code", sa.String(50), nullable=False),
        sa.Column("kro_name", sa.String(500), nullable=False),
        sa.Column("ro_code", sa.String(50), nullable=False),
        sa.Column("ro_name", sa.String(500), nullable=False),
        sa.Column("unit_eselon1_code", sa.String(50), nullable=False),
        sa.Column("unit_eselon1_name", sa.String(255), nullable=False),
        sa.Column("unit_eselon2_code", sa.String(50), nullable=False),
        sa.Column("unit_eselon2_name", sa.String(255), nullable=False),
        sa.Column("priority", sa.String(100), nullable=False),
        sa.Column("raw", postgresql.JSONB(), nullable=False),
        sa.Column("has_issue", sa.Boolean(), server_default="false", nullable=False),
        sa.ForeignKeyConstraint(["dataset_id"], ["master_ro_datasets.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_master_ro_rows_dataset_id", "master_ro_rows", ["dataset_id"])
    op.create_index("ix_master_ro_rows_has_issue", "master_ro_rows", ["has_issue"])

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

    # -------------------------------------------------------------------------
    # CHECKLIST VERSIONS
    # -------------------------------------------------------------------------
    op.create_table(
        "checklist_versions",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("nama_versi", sa.String(255), nullable=False),
        sa.Column("screening_1_items", postgresql.JSONB(), nullable=True),
        sa.Column("screening_2_items", postgresql.JSONB(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_checklist_versions_is_active", "checklist_versions", ["is_active"])

    # -------------------------------------------------------------------------
    # REFERENCE DOCUMENTS
    # -------------------------------------------------------------------------
    op.create_table(
        "reference_documents",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("doc_type", sa.String(50), nullable=False),
        sa.Column("number", sa.String(255), nullable=True),
        sa.Column("effective_year", sa.Integer(), nullable=True),
        sa.Column("validity", sa.Enum("berlaku", "draf", "historis", name="reference_document_validity_enum", create_constraint=True), server_default="berlaku", nullable=False),
        sa.Column("filename", sa.String(500), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("storage_key", sa.String(1000), nullable=False),
        sa.Column("status", sa.Enum("pending", "processing", "active", "failed", "inactive", name="reference_document_status_enum", create_constraint=True), server_default="pending", nullable=False),
        sa.Column("chunks_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("uploaded_by", sa.UUID(), nullable=False),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["uploaded_by"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("sha256"),
    )
    op.create_index("ix_reference_documents_status", "reference_documents", ["status"])

    # -------------------------------------------------------------------------
    # REFERENCE TABLES
    # -------------------------------------------------------------------------
    op.create_table(
        "reference_tables",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("table_type", sa.Enum("bas", "sbm", name="reference_table_type_enum", create_constraint=True), nullable=False),
        sa.Column("fiscal_year", sa.Integer(), nullable=False),
        sa.Column("source_document_id", sa.UUID(), nullable=True),
        sa.Column("status", sa.Enum("draft", "active", "superseded", name="reference_table_status_enum", create_constraint=True), server_default="draft", nullable=False),
        sa.Column("row_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("verification_note", sa.Text(), nullable=True),
        sa.Column("created_by", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["source_document_id"], ["reference_documents.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_reference_tables_fiscal_year", "reference_tables", ["fiscal_year"])
    op.create_index("ix_reference_tables_status", "reference_tables", ["status"])

    op.create_table(
        "reference_table_rows",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("table_id", sa.UUID(), nullable=False),
        sa.Column("values", postgresql.JSONB(), nullable=False),
        sa.Column("source_page", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["table_id"], ["reference_tables.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_reference_table_rows_table_id", "reference_table_rows", ["table_id"])

    # -------------------------------------------------------------------------
    # REVIEW REQUESTS
    # -------------------------------------------------------------------------
    op.create_table(
        "review_requests",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("satker_id", sa.UUID(), nullable=False),
        sa.Column("master_ro_row_id", sa.UUID(), nullable=False),
        sa.Column("fiscal_year", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("proposal_category", sa.Enum("K1", "K2", "K3", "K4", name="proposal_category_enum", create_constraint=True), nullable=False),
        sa.Column("hierarchy_snapshot", postgresql.JSONB(), nullable=False),
        sa.Column("tor_storage_key", sa.String(1000), nullable=False),
        sa.Column("tor_sha256", sa.String(64), nullable=False),
        sa.Column("tor_filename", sa.String(500), nullable=False),
        sa.Column("tor_size_bytes", sa.Integer(), nullable=False),
        sa.Column("rab_storage_key", sa.String(1000), nullable=False),
        sa.Column("rab_sha256", sa.String(64), nullable=False),
        sa.Column("rab_filename", sa.String(500), nullable=False),
        sa.Column("rab_size_bytes", sa.Integer(), nullable=False),
        sa.Column("status", sa.Enum("menunggu_review", "dalam_proses", "siap_diverifikasi", "selesai_revisi", "selesai_disetujui", "gagal", name="review_request_status_enum", create_constraint=True), server_default="menunggu_review", nullable=False),
        sa.Column("version_number", sa.Integer(), server_default="1", nullable=False),
        sa.Column("extraction_path", sa.String(20), nullable=True),
        sa.Column("parent_request_id", sa.UUID(), nullable=True),
        sa.Column("resubmission_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["satker_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["master_ro_row_id"], ["master_ro_rows.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["parent_request_id"], ["review_requests.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_review_requests_satker_id", "review_requests", ["satker_id"])
    op.create_index("ix_review_requests_status", "review_requests", ["status"])
    op.create_index("ix_review_requests_fiscal_year", "review_requests", ["fiscal_year"])
    op.create_index("ix_review_requests_parent_request_id", "review_requests", ["parent_request_id"])

    # -------------------------------------------------------------------------
    # REVIEW RUNS + PIPELINE STAGES + EXTRACTION RESULTS
    # -------------------------------------------------------------------------
    op.create_table(
        "review_runs",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("review_request_id", sa.UUID(), nullable=False),
        sa.Column("checklist_version_id", sa.UUID(), nullable=False),
        sa.Column("extraction_path", sa.String(20), nullable=True),
        sa.Column("provenance", postgresql.JSONB(), nullable=True),
        sa.Column("started_by", sa.UUID(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["review_request_id"], ["review_requests.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["checklist_version_id"], ["checklist_versions.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["started_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_review_runs_review_request_id", "review_runs", ["review_request_id"])

    op.create_table(
        "pipeline_stages",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("run_id", sa.UUID(), nullable=False),
        sa.Column("stage", sa.Enum("extraction", "format_check", "sectioning", "reference_table_check", "retrieval", "substance_assessment", "categorization", "aggregation", name="pipeline_stage_enum", create_constraint=True), nullable=False),
        sa.Column("status", sa.Enum("menunggu", "berjalan", "selesai", "gagal", "dilewati", name="pipeline_stage_status_enum", create_constraint=True), server_default="menunggu", nullable=False),
        sa.Column("message", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["run_id"], ["review_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_pipeline_stages_run_id", "pipeline_stages", ["run_id"])

    op.create_table(
        "extraction_results",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("run_id", sa.UUID(), nullable=False),
        sa.Column("kind", sa.Enum("tor", "rab", "format_check", name="extraction_kind_enum", create_constraint=True), nullable=False),
        sa.Column("schema_version", sa.String(20), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.ForeignKeyConstraint(["run_id"], ["review_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_extraction_results_run_id", "extraction_results", ["run_id"])

    # -------------------------------------------------------------------------
    # HASIL REVIEW + EDIT HISTORY
    # -------------------------------------------------------------------------
    op.create_table(
        "hasil_reviews",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("review_request_id", sa.UUID(), nullable=False),
        sa.Column("run_id", sa.UUID(), nullable=False),
        sa.Column("hasil_ai", postgresql.JSONB(), nullable=True),
        sa.Column("hasil_final", postgresql.JSONB(), nullable=True),
        sa.Column("final_revision", sa.Integer(), server_default="0", nullable=False),
        sa.Column("final_category", sa.Enum("K1", "K2", "K3", "K4", name="final_category_enum", create_constraint=True), nullable=True),
        sa.Column("decision", sa.Enum("selesai_revisi", "selesai_disetujui", name="final_decision_enum", create_constraint=True), nullable=True),
        sa.Column("finalized_by", sa.UUID(), nullable=True),
        sa.Column("finalized_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["review_request_id"], ["review_requests.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["run_id"], ["review_runs.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["finalized_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("review_request_id"),
    )
    op.create_index("ix_hasil_reviews_review_request_id", "hasil_reviews", ["review_request_id"])

    op.create_table(
        "hasil_final_edits",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("hasil_review_id", sa.UUID(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("item_id", sa.UUID(), nullable=True),
        sa.Column("field", sa.String(100), nullable=False),
        sa.Column("old_value", postgresql.JSONB(), nullable=True),
        sa.Column("new_value", postgresql.JSONB(), nullable=True),
        sa.Column("change_reason", sa.Text(), nullable=True),
        sa.Column("changed_by", sa.UUID(), nullable=False),
        sa.Column("changed_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["hasil_review_id"], ["hasil_reviews.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["changed_by"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_hasil_final_edits_hasil_review_id", "hasil_final_edits", ["hasil_review_id"])

    # -------------------------------------------------------------------------
    # NOTIFICATIONS
    # -------------------------------------------------------------------------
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

    # -------------------------------------------------------------------------
    # CURATION SAMPLES + EXPORTS
    # -------------------------------------------------------------------------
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


def downgrade() -> None:
    op.drop_table("curation_exports")
    op.drop_table("curation_samples")
    op.drop_table("notifications")
    op.drop_table("hasil_final_edits")
    op.drop_table("hasil_reviews")
    op.drop_table("extraction_results")
    op.drop_table("pipeline_stages")
    op.drop_table("review_runs")
    op.drop_table("review_requests")
    op.drop_table("reference_table_rows")
    op.drop_table("reference_tables")
    op.drop_table("reference_documents")
    op.drop_table("checklist_versions")
    op.drop_table("master_ro_issues")
    op.drop_table("master_ro_rows")
    op.drop_table("master_ro_datasets")
    op.drop_table("users")

    for name in [
        "export_status_enum", "curation_status_enum", "final_decision_enum", "final_category_enum",
        "extraction_kind_enum", "pipeline_stage_status_enum", "pipeline_stage_enum",
        "review_request_status_enum", "proposal_category_enum",
        "reference_table_status_enum", "reference_table_type_enum",
        "reference_document_status_enum", "reference_document_validity_enum",
        "dataset_status_enum", "master_ro_issue_type_enum", "user_role_enum",
    ]:
        sa.Enum(name=name).drop(op.get_bind(), checkfirst=True)
