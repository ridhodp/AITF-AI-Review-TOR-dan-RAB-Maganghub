from __future__ import annotations
import math
from dataclasses import dataclass, field

from notebook_v2.core import quote_grounded


@dataclass
class EvidenceItem:
    evidence_id: str
    chunk_id: str
    document_id: str
    document_version_id: str
    rank: int
    score: float
    text: str
    source_file: str
    page_numbers: list[int] = field(default_factory=list)
    headings: list[str] = field(default_factory=list)
    role: str = "REFERENCE"
    authority: str = "final"
    applicability: str = "confirmed"


@dataclass
class RabItem:
    rab_item_id: str
    component: str
    volume: float
    unit: str
    unit_price: float
    total: float
    account_code: str = ""
    notes: str = ""


@dataclass
class RuleResult:
    rule_id: str
    criterion_id: str
    result: str
    detail: str = ""


@dataclass
class CriterionSpec:
    criterion_id: str
    question: str
    rubric: str
    required_roles: list[str] = field(default_factory=lambda: ["TOR"])
    # Reference-search query from the chunking team's GT sheet (column "Query").
    # Empty -> search with `question`.
    retrieval_query: str = ""


@dataclass
class ReviewContext:
    review_id: str
    budget_year: int = 2026
    prescreening_1_status: str = "PASS"


@dataclass
class LLMInput:
    schema_version: str = "aitf.llm-input.v1"
    review: ReviewContext = field(default_factory=lambda: ReviewContext(review_id=""))
    criterion: CriterionSpec = field(default_factory=lambda: CriterionSpec("", "", ""))
    tor: list[EvidenceItem] = field(default_factory=list)
    reference: list[EvidenceItem] = field(default_factory=list)
    rab_items: list[RabItem] = field(default_factory=list)
    rule_results: list[RuleResult] = field(default_factory=list)
    allowed_evidence_ids: list[str] = field(default_factory=list)

    def all_evidence(self) -> list[EvidenceItem]:
        return self.tor + self.reference


@dataclass
class Citation:
    evidence_id: str
    quote: str


@dataclass
class Screening1Result:
    schema_version: str = "aitf.llm-output.v1"
    review_id: str = ""
    criterion_id: str = ""
    status: str = ""
    analysis: str = ""
    reason: str = ""
    recommendation: str = ""
    citations: list[Citation] = field(default_factory=list)
    evidence_ids: list[str] = field(default_factory=list)
    rab_item_ids: list[str] = field(default_factory=list)
    confidence: float = 0.0
    candidate_only: bool = True
    human_review_required: bool = True
    technical_status: str = ""


@dataclass
class Screening2QuestionResult:
    query_id: str = ""
    criterion_id: str = ""
    status: str = ""
    reason: str = ""
    citations: list[Citation] = field(default_factory=list)
    confidence: float = 0.0
    technical_status: str = ""


@dataclass
class Screening2Result:
    schema_version: str = "aitf.screening2-output.v1"
    review_id: str = ""
    recommended_category: int = 0
    category_basis: str = ""
    question_results: list[Screening2QuestionResult] = field(default_factory=list)
    has_insufficient: bool = False
    candidate_only: bool = True
    human_review_required: bool = True


VALID_S1_STATUSES = {"PASS", "NOT_PASS", "INSUFFICIENT_EVIDENCE"}
VALID_S2_STATUSES = {"MATCH", "NO_MATCH", "INSUFFICIENT_EVIDENCE"}
VALID_TECHNICAL_STATUSES = {"", "MODEL_ERROR", "PARSE_FAILED", "VERIFICATION_FAILED"}


def validate_input(inp: LLMInput) -> list[str]:
    errors: list[str] = []
    if inp.schema_version != "aitf.llm-input.v1":
        errors.append("INVALID_SCHEMA_VERSION")
    if not inp.review.review_id:
        errors.append("MISSING_REVIEW_ID")
    if not inp.criterion.criterion_id:
        errors.append("MISSING_CRITERION_ID")
    all_ids = [e.evidence_id for e in inp.all_evidence()]
    if len(all_ids) != len(set(all_ids)):
        errors.append("DUPLICATE_EVIDENCE_ID")
    id_set = set(all_ids)
    for aid in inp.allowed_evidence_ids:
        if aid not in id_set:
            errors.append("ALLOWED_ID_NOT_IN_EVIDENCE")
            break
    role_present = {e.role for e in inp.all_evidence()}
    for role in inp.criterion.required_roles:
        if role == "RAB":
            if not inp.rab_items and "RAB" not in role_present:
                errors.append("MISSING_REQUIRED_RAB")
        elif role not in role_present:
            errors.append(f"MISSING_REQUIRED_{role}")
    return errors


def validate_screening1_result(result: Screening1Result, inp: LLMInput) -> list[str]:
    errors: list[str] = []
    if result.status not in VALID_S1_STATUSES and not result.technical_status:
        errors.append("INVALID_STATUS")
    if result.technical_status not in VALID_TECHNICAL_STATUSES:
        errors.append("INVALID_TECHNICAL_STATUS")
    if result.review_id != inp.review.review_id:
        errors.append("REVIEW_ID_MISMATCH")
    if result.criterion_id != inp.criterion.criterion_id:
        errors.append("CRITERION_ID_MISMATCH")
    allowed = set(inp.allowed_evidence_ids)
    if allowed and not set(result.evidence_ids) <= allowed:
        errors.append("UNKNOWN_EVIDENCE_ID")
    if result.status == "NOT_PASS" and not result.recommendation.strip():
        errors.append("MISSING_RECOMMENDATION")
    if not (isinstance(result.confidence, (int, float))
            and math.isfinite(result.confidence)
            and 0 <= result.confidence <= 1):
        errors.append("INVALID_CONFIDENCE")
    return errors


def validate_screening2_question_result(
    result: Screening2QuestionResult, inp: LLMInput, query_id: str
) -> list[str]:
    errors: list[str] = []
    if result.query_id != query_id:
        errors.append("QUERY_ID_MISMATCH")
    if result.criterion_id != inp.criterion.criterion_id:
        errors.append("CRITERION_ID_MISMATCH")
    if result.status not in VALID_S2_STATUSES:
        errors.append("INVALID_STATUS")
    if result.technical_status not in VALID_TECHNICAL_STATUSES:
        errors.append("INVALID_TECHNICAL_STATUS")
    if not (isinstance(result.confidence, (int, float))
            and math.isfinite(result.confidence)
            and 0 <= result.confidence <= 1):
        errors.append("INVALID_CONFIDENCE")
    evidence = {e.evidence_id: e for e in inp.all_evidence()}
    for citation in result.citations:
        source = evidence.get(citation.evidence_id)
        if not source:
            errors.append("UNKNOWN_EVIDENCE_ID")
        elif not quote_grounded(citation.quote, source.text):
            errors.append("QUOTE_NOT_IN_EVIDENCE")
        elif len(citation.quote.split()) > 40:
            errors.append("INVALID_QUOTE_LENGTH")
    if result.status == "MATCH" and not result.citations:
        errors.append("MATCH_WITHOUT_CITATION")
    return list(dict.fromkeys(errors))
