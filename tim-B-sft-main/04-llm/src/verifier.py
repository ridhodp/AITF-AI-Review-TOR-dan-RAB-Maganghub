VALID_STATUSES = {"PASS", "NOT_PASS", "INSUFFICIENT_EVIDENCE"}


def verify(case: dict, evaluation: dict) -> dict:
    errors = []
    hit_ids = {hit["id"] for hit in case["hits"]}
    tor_ids = {hit["id"] for hit in case["hits"] if hit["role"] == "TOR"}

    if evaluation.get("case_id") != case.get("case_id"):
        errors.append("CASE_ID_MISMATCH")
    if evaluation.get("criterion_id") != case.get("criterion", {}).get("id"):
        errors.append("CRITERION_ID_MISMATCH")
    if evaluation.get("status") not in VALID_STATUSES:
        errors.append("INVALID_STATUS")
    if not evaluation.get("reason"):
        errors.append("MISSING_REASON")
    if not set(evaluation.get("evidence_ids", [])).issubset(hit_ids):
        errors.append("UNKNOWN_EVIDENCE_ID")
    if evaluation.get("status") in {"PASS", "NOT_PASS"} and not set(
        evaluation.get("evidence_ids", [])
    ).intersection(tor_ids):
        errors.append("MISSING_TOR_EVIDENCE")

    return {
        "valid": not errors,
        "errors": errors,
        "checks": {
            "identity": not any("MISMATCH" in error for error in errors),
            "status": "INVALID_STATUS" not in errors,
            "citations": "UNKNOWN_EVIDENCE_ID" not in errors,
            "tor_evidence": "MISSING_TOR_EVIDENCE" not in errors,
        },
    }
