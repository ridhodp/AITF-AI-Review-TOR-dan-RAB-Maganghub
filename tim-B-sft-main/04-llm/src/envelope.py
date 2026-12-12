from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

from .schemas import LLMInput, Screening1Result, Screening2Result


def input_to_dict(value: LLMInput) -> dict[str, Any]:
    """Serialize the canonical input without ground-truth fields."""
    data = asdict(value)
    data["review"] = asdict(value.review)
    data["criterion"] = asdict(value.criterion)
    data["evidence"] = {
        "tor": [asdict(x) for x in value.tor],
        "reference": [asdict(x) for x in value.reference],
        "rab_items": [asdict(x) for x in value.rab_items],
        "rule_results": [asdict(x) for x in value.rule_results],
    }
    data["constraints"] = {
        "allowed_evidence_ids": value.allowed_evidence_ids,
        "max_citations": 4,
        "candidate_only": True,
        "human_review_required": True,
    }
    data.pop("tor", None)
    data.pop("reference", None)
    data.pop("rab_items", None)
    data.pop("rule_results", None)
    data.pop("allowed_evidence_ids", None)
    return data


def write_input(value: LLMInput, path: str | Path) -> None:
    Path(path).write_text(json.dumps(input_to_dict(value), ensure_ascii=False, indent=2), encoding="utf-8")


def screening1_to_dict(result: Screening1Result) -> dict[str, Any]:
    data = asdict(result)
    data["citations"] = [asdict(c) for c in result.citations]
    return data


def screening2_to_dict(result: Screening2Result) -> dict[str, Any]:
    return {
        "schema_version": result.schema_version,
        "review_id": result.review_id,
        "recommended_category": result.recommended_category,
        "category_basis": result.category_basis,
        "has_insufficient": result.has_insufficient,
        "question_results": [
            {
                "query_id": q.query_id,
                "criterion_id": q.criterion_id,
                "status": q.status,
                "reason": q.reason,
                "citations": [asdict(c) for c in q.citations],
                "confidence": q.confidence,
                "technical_status": q.technical_status,
            }
            for q in result.question_results
        ],
        "candidate_only": result.candidate_only,
        "human_review_required": result.human_review_required,
    }


def review_envelope(
    review_id: str,
    screening1: list[Screening1Result],
    screening2: Screening2Result,
    run: dict[str, Any],
) -> dict[str, Any]:
    """One payload per review for the backend: both screenings plus run metadata."""
    return {
        "schema_version": "aitf.review-envelope.v1",
        "review_id": review_id,
        "run": run,
        "screening1": [screening1_to_dict(r) for r in screening1],
        "screening2": screening2_to_dict(screening2),
        "candidate_only": True,
        "human_review_required": True,
    }
