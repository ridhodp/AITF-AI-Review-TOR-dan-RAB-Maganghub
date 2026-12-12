from __future__ import annotations

import json
from typing import Protocol

from notebook_v2.core import parse_json, run_attempts
from .config import LLMConfig
from .schemas import (
    Citation, CriterionSpec, LLMInput, ReviewContext,
    Screening1Result, Screening2QuestionResult, Screening2Result,
    validate_screening2_question_result,
)
from .adapter import RetrievalAdapter, DatabaseAdapter
from .prompts import build_screening1_prompt, build_screening2_prompt


class ModelLike(Protocol):
    @property
    def loaded(self) -> bool: ...
    def generate(self, system: str, user: str, prefill: str = "{") -> tuple[str, int]: ...


def trim_quotes(text: str, max_words: int = 40) -> str:
    """Cut over-long quotes to their first `max_words` words. A prefix of a verbatim
    quote stays verbatim, so grounding is unchanged. Unparseable text passes through."""
    try:
        data = parse_json(text)
    except ValueError:
        return text
    changed = False
    for key in ("quotes", "citations"):
        for q in data.get(key) or []:
            if isinstance(q, dict) and isinstance(q.get("quote"), str):
                words = q["quote"].split()
                if len(words) > max_words:
                    q["quote"] = " ".join(words[:max_words])
                    q["trimmed"] = True
                    changed = True
    return json.dumps(data, ensure_ascii=False) if changed else text

def _window(items: list, criterion: CriterionSpec, max_chars: int, budget: int = 0) -> list:
    """Cut long evidence to its most query-relevant verbatim window, so prompts fit the GPU.
    The window is a substring of the original, and the verifier checks quotes against it."""
    if max_chars <= 0:
        return items
    from dataclasses import replace
    from notebook_v2.core import evidence_window

    query = " ".join(filter(None, [criterion.question, criterion.rubric, criterion.retrieval_query]))
    keep = {"TOR", *[r for r in criterion.required_roles if r != "REFERENCE"]}
    out, used = [], 0
    for e in items:
        if len(e.text) > max_chars:
            e = replace(e, text=evidence_window(e.text, query, max_chars)["text"])
        # Total budget keeps prompts off the GPU OOM path; object evidence (TOR, required RAB) is always kept.
        if budget and e.role not in keep and used + len(e.text) > budget:
            continue
        out.append(e)
        used += len(e.text)
    return out

def _build_input(
    review_id: str,
    criterion: CriterionSpec,
    retrieval: RetrievalAdapter,
    database: DatabaseAdapter,
    max_chars: int = 1200,
    budget: int = 0,
) -> LLMInput:
    tor_hits = retrieval.search_tor(criterion.question, review_id)
    ref_hits = retrieval.search_reference(criterion.retrieval_query or criterion.question)
    if "RAB" in criterion.required_roles:
        seen = {e.evidence_id for e in ref_hits}
        ref_hits = ref_hits + [e for e in retrieval.search_rab(criterion.question) if e.evidence_id not in seen]
    rab_items = database.get_rab_items(review_id) if "RAB" in criterion.required_roles else []
    rule_results = database.get_rule_results(review_id) if "RAB" in criterion.required_roles else []
    tor_ids = {e.evidence_id for e in tor_hits}
    all_ev = _window(tor_hits + ref_hits, criterion, max_chars, budget)
    tor_hits = [e for e in all_ev if e.evidence_id in tor_ids]
    ref_hits = [e for e in all_ev if e.evidence_id not in tor_ids]
    return LLMInput(
        review=ReviewContext(review_id=review_id),
        criterion=criterion,
        tor=tor_hits,
        reference=ref_hits,
        rab_items=rab_items,
        rule_results=rule_results,
        allowed_evidence_ids=[e.evidence_id for e in all_ev],
    )


def _parse_s1(raw: dict, review_id: str, criterion_id: str) -> Screening1Result:
    citations = []
    for c in raw.get("citations", raw.get("quotes", [])):
        if isinstance(c, dict):
            citations.append(Citation(c.get("evidence_id", ""), c.get("quote", "")))
    return Screening1Result(
        review_id=review_id,
        criterion_id=criterion_id,
        status=raw.get("status", ""),
        analysis=raw.get("analysis", ""),
        reason=raw.get("reason", ""),
        recommendation=raw.get("recommendation", ""),
        citations=citations,
        evidence_ids=raw.get("evidence_ids", []),
        rab_item_ids=raw.get("rab_item_ids", []),
        confidence=raw.get("confidence", 0.0),
    )


def _model_error_s1(review_id: str, criterion_id: str, note: str) -> Screening1Result:
    return Screening1Result(
        review_id=review_id,
        criterion_id=criterion_id,
        status="",
        reason=note,
        technical_status="MODEL_ERROR",
    )


def run_screening1(
    review_id: str,
    retrieval: RetrievalAdapter,
    database: DatabaseAdapter,
    model: ModelLike,
    config: LLMConfig,
) -> list[Screening1Result]:
    checklist = database.get_checklist("screening1")
    criteria = [c for c in checklist if c.criterion_id in config.screening1_criteria]
    results: list[Screening1Result] = []

    for criterion in criteria:
        if not model.loaded:
            results.append(_model_error_s1(review_id, criterion.criterion_id, "Model not loaded"))
            continue

        inp = _build_input(review_id, criterion, retrieval, database, config.evidence_chars, config.package_chars)
        system, user = build_screening1_prompt(inp)

        def gen(pkg, hint=None):
            prompt = user + (f"\n\nVALIDATOR FEEDBACK: {hint}" if hint else "")
            text, n_tokens = model.generate(system, prompt)
            return trim_quotes(text), n_tokens

        pkg = {
            "case_id": f"{review_id}-{criterion.criterion_id}",
            "criterion": {"id": criterion.criterion_id, "required_roles": criterion.required_roles},
            "coverage_warnings": [],
            "evidence": [
                {"evidence_id": e.evidence_id, "role": e.role, "text": e.text,
                 "authority": e.authority, "applicability": e.applicability}
                for e in inp.all_evidence()
            ],
        }
        run = run_attempts(pkg, gen, config.max_retries)
        if not run["verification"]["valid"]:
            note = "VERIFICATION_FAILED: " + ", ".join(run["verification"]["errors"])
            if run["result"].get("status") in ("MODEL_ERROR", "PARSE_FAILED"):
                note += f" ({str(run['result'].get('reason', ''))[:300]})"
            result = _model_error_s1(review_id, criterion.criterion_id, note)
            result.technical_status = "VERIFICATION_FAILED"
        else:
            result = _parse_s1(run["result"], review_id, criterion.criterion_id)
        results.append(result)

    return results


def _parse_s2_question(raw: dict, query_id: str, criterion_id: str) -> Screening2QuestionResult:
    citations = []
    for c in raw.get("citations", []):
        if isinstance(c, dict):
            citations.append(Citation(c.get("evidence_id", ""), c.get("quote", "")))
    return Screening2QuestionResult(
        query_id=query_id,
        criterion_id=criterion_id,
        status=raw.get("status", ""),
        reason=raw.get("reason", ""),
        citations=citations,
        confidence=raw.get("confidence", 0.0),
    )


def run_screening2(
    review_id: str,
    retrieval: RetrievalAdapter,
    database: DatabaseAdapter,
    model: ModelLike,
    config: LLMConfig,
) -> Screening2Result:
    checklist = database.get_checklist("screening2")
    checklist_map = {c.criterion_id: c for c in checklist}

    all_results: list[Screening2QuestionResult] = []
    has_insufficient = False
    recommended_category = 0
    category_basis = ""

    for cat_num in sorted(config.category_groups):
        query_ids = config.category_groups[cat_num]
        group_results: list[Screening2QuestionResult] = []

        for qid in query_ids:
            criterion = checklist_map.get(qid)
            if not criterion:
                group_results.append(Screening2QuestionResult(
                    query_id=qid, status="INSUFFICIENT_EVIDENCE",
                    reason="Criterion not found in checklist",
                    technical_status="VERIFICATION_FAILED",
                ))
                continue

            if not model.loaded:
                group_results.append(Screening2QuestionResult(
                    query_id=qid, criterion_id=criterion.criterion_id,
                    status="INSUFFICIENT_EVIDENCE", reason="Model not loaded",
                    technical_status="MODEL_ERROR",
                ))
                continue

            inp = _build_input(review_id, criterion, retrieval, database, config.evidence_chars, config.package_chars)
            system, user = build_screening2_prompt(inp, qid)

            try:
                text, _ = model.generate(system, user)
                raw = parse_json(trim_quotes(text))
                qr = _parse_s2_question(raw, qid, criterion.criterion_id)
                errors = validate_screening2_question_result(qr, inp, qid)
                if errors:
                    qr.status = "INSUFFICIENT_EVIDENCE"
                    qr.technical_status = "VERIFICATION_FAILED"
                    qr.reason = "Verification failed: " + ", ".join(errors)
            except Exception as exc:
                qr = Screening2QuestionResult(
                    query_id=qid, criterion_id=criterion.criterion_id,
                    status="INSUFFICIENT_EVIDENCE", reason=f"Error: {exc}",
                    technical_status="PARSE_FAILED" if isinstance(exc, ValueError) else "MODEL_ERROR",
                )
            group_results.append(qr)

        all_results.extend(group_results)

        group_match = [r for r in group_results if r.status == "MATCH"]
        group_insuff = [r for r in group_results if r.status == "INSUFFICIENT_EVIDENCE"]

        if group_match:
            recommended_category = cat_num
            category_basis = ", ".join(f"{r.query_id}: MATCH" for r in group_match)
            break

        if group_insuff:
            has_insufficient = True

    if recommended_category == 0 and not has_insufficient:
        recommended_category = 4
        category_basis = "No category matched; fallback to Category 4"

    return Screening2Result(
        review_id=review_id,
        recommended_category=recommended_category,
        category_basis=category_basis,
        question_results=all_results,
        has_insufficient=has_insufficient,
    )
