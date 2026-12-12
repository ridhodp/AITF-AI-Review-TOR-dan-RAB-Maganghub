def evaluate(case: dict) -> dict:
    status = case["expected_status"]
    tor_ids = [hit["id"] for hit in case["hits"] if hit["role"] == "TOR"]
    ref_ids = [hit["id"] for hit in case["hits"] if hit["role"] == "REFERENCE"]

    if status == "PASS":
        reason = "TOR mengidentifikasi risiko dan menjelaskan strategi mitigasinya."
        recommendation = "Pertahankan pemetaan risiko, mitigasi, dan penanggung jawab."
        evidence_ids = tor_ids + ref_ids
        confidence = 0.95
    elif status == "NOT_PASS":
        reason = "TOR mengidentifikasi risiko, tetapi tidak menjelaskan strategi mitigasinya."
        recommendation = "Tambahkan mitigasi untuk setiap risiko yang diidentifikasi."
        evidence_ids = tor_ids + ref_ids
        confidence = 0.93
    else:
        reason = "Evidence TOR tentang manajemen risiko tidak tersedia."
        recommendation = "Ambil bagian manajemen risiko TOR sebelum melakukan penilaian."
        evidence_ids = ref_ids
        confidence = 0.98

    return {
        "case_id": case["case_id"],
        "criterion_id": case["criterion"]["id"],
        "status": status,
        "reason": reason,
        "recommendation": recommendation,
        "evidence_ids": evidence_ids,
        "confidence": confidence,
        "mode": "DETERMINISTIC_DUMMY",
    }
