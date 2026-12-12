"""
Package models — ekspor semua SQLAlchemy ORM models dan enum types.

Urutan import penting: model target FK harus diimpor sebelum model yang merujuknya
agar SQLAlchemy dapat me-resolve forward references dengan benar.
"""

from app.core.database import Base  # noqa: F401

# 1. Tidak ada dependency
from app.models.user import User, UserRole  # noqa: F401
from app.models.unit import UnitEselon1, UnitEselon2  # noqa: F401

# 2. Bergantung pada User
from app.models.master_ro import MasterRORow  # noqa: F401
from app.models.checklist_version import ChecklistVersion  # noqa: F401
from app.models.checklist_builtin_item import ChecklistBuiltinItem  # noqa: F401
from app.models.category import Category  # noqa: F401
from app.models.reference_document import (  # noqa: F401
    ReferenceDocument,
    ReferenceDocumentStatus,
    ReferenceDocumentValidity,
)
from app.models.reference_table import (  # noqa: F401
    ReferenceTable,
    ReferenceTableRow,
    ReferenceTableType,
    ReferenceTableStatus,
)

# 3. Bergantung pada User, MasterRORow
from app.models.review_request import ReviewRequest, ReviewRequestStatus, ProposalCategory  # noqa: F401
from app.models.review_request_draft import ReviewRequestDraft  # noqa: F401

# 4. Bergantung pada ReviewRequest, ChecklistVersion, User
from app.models.review_run import (  # noqa: F401
    ReviewRun,
    PipelineStage,
    ExtractionResult,
    PipelineStageEnum,
    PipelineStageStatus,
    ExtractionKind,
)

# 5. Bergantung pada ReviewRequest, ReviewRun, User
from app.models.hasil_review import (  # noqa: F401
    HasilReview,
    HasilFinalEdit,
    FinalDecision,
    FinalCategory,
)

__all__ = [
    "Base",
    # User
    "User", "UserRole",
    # Master RO
    "MasterRORow",
    # Checklist
    "ChecklistVersion", "ChecklistBuiltinItem",
    # Kategori Screening 2
    "Category",
    # Reference documents & tables
    "ReferenceDocument", "ReferenceDocumentStatus", "ReferenceDocumentValidity",
    "ReferenceTable", "ReferenceTableRow", "ReferenceTableType", "ReferenceTableStatus",
    # Review request
    "ReviewRequest", "ReviewRequestStatus", "ProposalCategory", "ReviewRequestDraft",
    # Review run & pipeline
    "ReviewRun", "PipelineStage", "ExtractionResult",
    "PipelineStageEnum", "PipelineStageStatus", "ExtractionKind",
    # Hasil review
    "HasilReview", "HasilFinalEdit", "FinalDecision", "FinalCategory",
]
