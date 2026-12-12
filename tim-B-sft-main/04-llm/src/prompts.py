from __future__ import annotations

from .schemas import LLMInput

SCREENING1_SYSTEM = (
    "Anda asisten reviu TOR/RAB pemerintah. Nilai satu kriteria berdasarkan evidence yang disediakan.\n"
    "- PASS: evidence objek memenuhi rubrik.\n"
    "- NOT_PASS: evidence objek tidak memenuhi rubrik. Berikan rekomendasi konkret.\n"
    "- INSUFFICIENT_EVIDENCE: evidence yang disediakan belum cukup untuk menilai.\n"
    "Referensi draft atau applicability unknown bukan aturan final.\n"
    "Kutip persis dari evidence: salin satu potongan kalimat 8–25 kata apa adanya, tanpa mengubah, menyingkat, atau menggabungkan kalimat. "
    "Seluruh isi JSON wajib Bahasa Indonesia. analysis dan reason masing-masing maksimal 2 kalimat.\n"
    "confidence adalah keyakinan model 0.0–1.0, bukan probabilitas terkalibrasi."
)

SCREENING2_SYSTEM = (
    "Anda asisten kategorisasi Rincian Output. Tentukan apakah RO termasuk dalam kategori yang ditanyakan "
    "berdasarkan evidence.\n"
    "- MATCH: evidence menunjukkan RO sesuai kategori.\n"
    "- NO_MATCH: evidence menunjukkan RO tidak sesuai kategori.\n"
    "- INSUFFICIENT_EVIDENCE: evidence belum cukup untuk menentukan.\n"
    "Kutip persis dari evidence: salin satu potongan kalimat 8–25 kata apa adanya, tanpa mengubah, menyingkat, atau menggabungkan kalimat. "
    "Seluruh isi JSON wajib Bahasa Indonesia. reason maksimal 2 kalimat."
)


def _evidence_block(ev) -> str:
    loc_parts = []
    if ev.page_numbers:
        loc_parts.append(f"hal. {','.join(map(str, ev.page_numbers))}")
    if ev.headings:
        loc_parts.append(' > '.join(ev.headings))
    loc = ' | '.join(loc_parts) if loc_parts else '-'
    return (
        f"[{ev.evidence_id}] role={ev.role} type={ev.authority} "
        f"source={ev.source_file} location={loc} "
        f"authority={ev.authority} applicability={ev.applicability}\n"
        f"{ev.text}"
    )


def build_screening1_prompt(inp: LLMInput) -> tuple[str, str]:
    from notebook_v2.core import strict_json_instruction

    lines = [
        f"REVIEW {inp.review.review_id}",
        f"CRITERION {inp.criterion.criterion_id}: {inp.criterion.question}",
        f"RUBRIC: {inp.criterion.rubric}",
        f"REQUIRED OBJECT CHANNELS: {inp.criterion.required_roles}",
        "EVIDENCE:",
    ]
    for ev in inp.all_evidence():
        lines.append(_evidence_block(ev))
    if inp.rab_items:
        lines.append("RAB ITEMS:")
        for r in inp.rab_items:
            lines.append(f"  [{r.rab_item_id}] {r.component} | {r.volume} {r.unit} × {r.unit_price} = {r.total} | akun {r.account_code}")
    if inp.rule_results:
        lines.append("RULE RESULTS:")
        for rr in inp.rule_results:
            lines.append(f"  [{rr.rule_id}] {rr.criterion_id}: {rr.result} — {rr.detail}")

    allowed = inp.allowed_evidence_ids or [e.evidence_id for e in inp.all_evidence()]
    case_id = f"{inp.review.review_id}-{inp.criterion.criterion_id}"
    lines.append(strict_json_instruction(case_id, inp.criterion.criterion_id, allowed))

    return SCREENING1_SYSTEM, '\n\n'.join(lines)


def build_screening2_prompt(inp: LLMInput, query_id: str) -> tuple[str, str]:
    lines = [
        f"REVIEW {inp.review.review_id}",
        f"QUERY {query_id}",
        f"QUESTION: {inp.criterion.question}",
        f"RUBRIC: {inp.criterion.rubric}",
        "EVIDENCE:",
    ]
    for ev in inp.all_evidence():
        lines.append(_evidence_block(ev))

    allowed = inp.allowed_evidence_ids or [e.evidence_id for e in inp.all_evidence()]
    allowed_str = ', '.join(allowed)
    lines.append(
        f'OUTPUT WAJIB tepat satu objek JSON. Ikuti bentuk ini:\n'
        f'{{\n'
        f'  "query_id": "{query_id}",\n'
        f'  "criterion_id": "{inp.criterion.criterion_id}",\n'
        f'  "status": "MATCH|NO_MATCH|INSUFFICIENT_EVIDENCE",\n'
        f'  "reason": "alasan ringkas",\n'
        f'  "citations": [{{"evidence_id": "TOR1", "quote": "salinan persis 8-25 kata"}}],\n'
        f'  "confidence": 0.0\n'
        f'}}\n'
        f'ID evidence yang diizinkan hanya: {allowed_str}.'
    )

    return SCREENING2_SYSTEM, '\n\n'.join(lines)
