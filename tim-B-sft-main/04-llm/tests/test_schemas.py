import unittest

from src.schemas import (
    EvidenceItem, CriterionSpec, ReviewContext, LLMInput, RabItem,
    Citation, Screening1Result, Screening2QuestionResult,
    validate_input, validate_screening1_result, validate_screening2_question_result,
)
from src.envelope import input_to_dict, screening1_to_dict, screening2_to_dict


def _ev(eid, role="TOR"):
    return EvidenceItem(
        evidence_id=eid, chunk_id=f"c-{eid}", document_id="DOC-1",
        document_version_id="DOC-1-v1", rank=1, score=0.9,
        text="Risiko keterlambatan ditangani melalui pemeriksaan berkala.",
        source_file="tor.pdf", role=role,
    )


def _inp(**kw):
    defaults = dict(
        review=ReviewContext(review_id="REV-001"),
        criterion=CriterionSpec("II.C.2", "Risiko?", "Ada risiko dan mitigasi.", ["TOR"]),
        tor=[_ev("TOR1")],
        reference=[_ev("REF1", "REFERENCE")],
        allowed_evidence_ids=["TOR1", "REF1"],
    )
    defaults.update(kw)
    return LLMInput(**defaults)


class ValidateInputTest(unittest.TestCase):
    def test_valid_passes(self):
        self.assertEqual(validate_input(_inp()), [])

    def test_envelope_excludes_ground_truth(self):
        data = input_to_dict(_inp())
        serialized = str(data)
        self.assertIn("evidence", data)
        self.assertNotIn("answer", serialized)
        self.assertNotIn("klaim", serialized)
        self.assertNotIn("is_evidence", serialized)

    def test_results_serialize_to_json(self):
        import json
        from src.schemas import Screening2Result, Screening2QuestionResult

        result = Screening1Result(
            review_id="REV-001", criterion_id="II.C.2", status="PASS",
            analysis="ok", reason="ok", confidence=0.8,
            evidence_ids=["TOR1"],
            citations=[Citation("TOR1", "Risiko keterlambatan")],
        )
        json.dumps(screening1_to_dict(result))

        s2 = Screening2Result(
            review_id="REV-001", recommended_category=1, category_basis="C01-Q2: MATCH",
            question_results=[Screening2QuestionResult(
                query_id="C01-Q2", criterion_id="C01-Q2", status="MATCH",
                reason="ok", confidence=0.8,
                citations=[Citation("TOR1", "Risiko keterlambatan")],
            )],
        )
        json.dumps(screening2_to_dict(s2))

    def test_missing_review_id(self):
        inp = _inp(review=ReviewContext(review_id=""))
        self.assertIn("MISSING_REVIEW_ID", validate_input(inp))

    def test_missing_criterion_id(self):
        inp = _inp(criterion=CriterionSpec("", "q", "r"))
        self.assertIn("MISSING_CRITERION_ID", validate_input(inp))

    def test_duplicate_evidence_id(self):
        inp = _inp(tor=[_ev("TOR1"), _ev("TOR1")])
        self.assertIn("DUPLICATE_EVIDENCE_ID", validate_input(inp))

    def test_allowed_id_not_in_evidence(self):
        inp = _inp(allowed_evidence_ids=["TOR1", "GHOST"])
        self.assertIn("ALLOWED_ID_NOT_IN_EVIDENCE", validate_input(inp))

    def test_missing_required_role(self):
        inp = _inp(
            criterion=CriterionSpec("IV.A.1", "q", "r", ["TOR", "RAB"]),
            tor=[_ev("TOR1")], reference=[], rab_items=[],
        )
        errs = validate_input(inp)
        self.assertIn("MISSING_REQUIRED_RAB", errs)

    def test_rab_items_satisfy_rab_role(self):
        inp = _inp(
            criterion=CriterionSpec("IV.A.1", "q", "r", ["TOR", "RAB"]),
            rab_items=[RabItem("R1", "Sewa", 1, "paket", 1e6, 1e6)],
        )
        errs = validate_input(inp)
        self.assertNotIn("MISSING_REQUIRED_RAB", errs)


class ValidateResultTest(unittest.TestCase):
    def _inp(self):
        return _inp()

    def _res(self, **kw):
        defaults = dict(
            review_id="REV-001", criterion_id="II.C.2", status="PASS",
            analysis="ok", reason="ok", recommendation="", confidence=0.8,
            evidence_ids=["TOR1"],
        )
        defaults.update(kw)
        return Screening1Result(**defaults)

    def test_valid_passes(self):
        self.assertEqual(validate_screening1_result(self._res(), self._inp()), [])

    def test_invalid_status(self):
        errs = validate_screening1_result(self._res(status="MAYBE"), self._inp())
        self.assertIn("INVALID_STATUS", errs)

    def test_not_pass_needs_recommendation(self):
        errs = validate_screening1_result(self._res(status="NOT_PASS", recommendation=""), self._inp())
        self.assertIn("MISSING_RECOMMENDATION", errs)

    def test_confidence_out_of_range(self):
        errs = validate_screening1_result(self._res(confidence=1.5), self._inp())
        self.assertIn("INVALID_CONFIDENCE", errs)

    def test_review_id_mismatch(self):
        errs = validate_screening1_result(self._res(review_id="OTHER"), self._inp())
        self.assertIn("REVIEW_ID_MISMATCH", errs)

    def test_criterion_id_mismatch(self):
        errs = validate_screening1_result(self._res(criterion_id="X"), self._inp())
        self.assertIn("CRITERION_ID_MISMATCH", errs)

    def test_unknown_evidence_id(self):
        errs = validate_screening1_result(self._res(evidence_ids=["GHOST"]), self._inp())
        self.assertIn("UNKNOWN_EVIDENCE_ID", errs)

    def test_screening2_match_requires_grounded_citation(self):
        result = Screening2QuestionResult(
            query_id="C01-Q2", criterion_id="II.C.2", status="MATCH",
            reason="match", confidence=0.8,
        )
        errs = validate_screening2_question_result(result, self._inp(), "C01-Q2")
        self.assertIn("MATCH_WITHOUT_CITATION", errs)
        result.citations = [Citation("TOR1", "Risiko keterlambatan")]
        self.assertEqual(validate_screening2_question_result(result, self._inp(), "C01-Q2"), [])

    def test_screening2_rejects_fabricated_quote(self):
        result = Screening2QuestionResult(
            query_id="C01-Q2", criterion_id="II.C.2", status="MATCH",
            reason="match", confidence=0.8,
            citations=[Citation("TOR1", "Kutipan yang tidak ada")],
        )
        errs = validate_screening2_question_result(result, self._inp(), "C01-Q2")
        self.assertIn("QUOTE_NOT_IN_EVIDENCE", errs)


if __name__ == "__main__":
    unittest.main()
